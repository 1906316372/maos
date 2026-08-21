"""完整会话旅程剧本：搜索 → 逐条点进阅读到底 → 后退 →（可翻页）→ 再次搜索 → 再逐条阅读。

比 browse_and_search 更接近真人一整段会话：
  · 每步都 wait_ready，等页面加载稳定才动下一步（不半截就走）
  · 一次搜索后会点进 2~3 条结果，每条都向下读到接近底部才返回
  · 结果不够看时会尝试翻下一页
  · 两次搜索都会走这套"浏览结果"流程

继承 browse_and_search 复用 _submit（提交自愈）与 _wait_url_change。
选择器/查询词全部来自 site profile，换站只改 sites/*.yaml；结果链接、结果页
搜索框、下一页均支持候选列表，逐个尝试，全未命中时优雅降级绝不崩。
"""
from __future__ import annotations

import json
import random
from typing import Any

from core.interfaces import BehaviorAdapter, Page
from core.runlog import RunLog

from .browse_and_search import BrowseAndSearch

# ---------------------------------------------------------------- 页面内 DOM 脚本
# 剧本本身站点无关，但"某元素此刻是否在视口内可点"这类判断必须问真实 DOM。
# Page.evaluate 是唯一被允许、且引擎无关的低层逃生舱：以下脚本在浏览器里执行，
# 对 playwright / undetected / nodriver 一视同仁。集中放这里，把 DOM 耦合关进
# 一个盒子，避免 querySelector / getBoundingClientRect 散落污染剧本主体。
#
# "可见"判据用元素中心同时落在视口的横竖范围内：这样 behavior.click 落到的中心点
# 一定在屏内。必须连横向一起判——只判纵向会把屏幕外（左侧抽屉/隐藏菜单里）的链接
# 也当成可见，点到负坐标点空。cx/cy=元素中心，vw/vh=视口宽高。
_VISIBLE = "r.width>4&&r.height>4&&cy>=60&&cy<=vh-60&&cx>=8&&cx<=vw-8"
_CENTERS = "const r=e.getBoundingClientRect(), cy=r.top+r.height/2, cx=r.left+r.width/2;"


def _js_mark_first_visible(selector: str, attr: str) -> str:
    """给匹配 selector 的、当前视口内第一条元素打上 attr 标记；返回是否命中。"""
    return (
        "(() => {"
        f"document.querySelectorAll('[{attr}]').forEach(x=>x.removeAttribute('{attr}'));"
        f"const ns=document.querySelectorAll({json.dumps(selector)}), vh=window.innerHeight, vw=window.innerWidth;"
        f"for (const e of ns){{{_CENTERS}"
        f"if({_VISIBLE}){{e.setAttribute('{attr}','1');return true;}}}}"
        "return false;})()"
    )


def _js_mark_random_visible_link(attr: str) -> str:
    """给视口内一个随机可见链接打上 attr 标记（随机数在浏览器里用 Math.random）。"""
    return (
        "(() => {"
        f"document.querySelectorAll('[{attr}]').forEach(x=>x.removeAttribute('{attr}'));"
        "const vh=window.innerHeight, vw=window.innerWidth;"
        "const as=[...document.querySelectorAll('a[href]')].filter(e=>{"
        f"{_CENTERS}return {_VISIBLE}&&/^https?:/.test(e.href);}});"
        "if(!as.length) return false;"
        f"as[Math.floor(Math.random()*as.length)].setAttribute('{attr}','1');return true;}})()"
    )


# 返回 [scrollY, innerHeight, scrollHeight]，用于判断是否读到底 / 无限加载
_JS_SCROLL_METRICS = ("(() => [Math.round(window.scrollY||window.pageYOffset||0),"
                      " window.innerHeight, document.body.scrollHeight])()")
_JS_SCROLL_Y = "(window.scrollY||window.pageYOffset||0)"


class SearchReadReturn(BrowseAndSearch):
    name = "search_read_return"

    def run(self, page: Page, behavior: BehaviorAdapter,
            site: dict[str, Any], log: RunLog) -> None:
        sel = site.get("selectors", {}) or {}
        q1 = site.get("query", "hello")
        q2 = site.get("query2", q1)

        # 1) 落地首页，等稳定
        page.goto(site["base_url"])
        page.wait_ready()
        behavior.dwell(log, "首屏观察")

        # 2) 首次搜索并提交
        if not self._enter_query(page, behavior, sel.get("search_box"), q1, log, clear=False):
            log.emit("scenario", "abort", "首页搜索框未命中，终止")
            return
        self._submit(page, behavior, sel, site, log)
        page.wait_ready()

        # 3) 浏览首搜结果：点进若干条，各自读到底再返回
        self._browse_results(page, behavior, sel, site, log, phase="一搜")

        # 4) 二次搜索：先滚回页顶（浏览后结果页停在很下面，顶部搜索框已滚出视口，
        #    不回顶就会点到屏幕外的负坐标而聚焦失败）；再用结果页内联框敲回车提交
        self._scroll_to_top(page, behavior, log)
        box2 = sel.get("results_search_box") or sel.get("search_box")
        if self._enter_query(page, behavior, box2, q2, log, clear=True):
            self._submit(page, behavior, sel, site, log, mode="enter")
        else:
            log.emit("scenario", "research", "结果页搜索框未命中，回首页重搜")
            page.goto(site["base_url"])
            page.wait_ready()
            behavior.dwell(log, "回到首页")
            if not self._enter_query(page, behavior, sel.get("search_box"), q2, log, clear=False):
                log.emit("scenario", "abort", "首页搜索框也未命中，结束")
                return
            self._submit(page, behavior, sel, site, log)
        page.wait_ready()

        # 5) 浏览二搜结果：同样点进若干条读到底
        self._browse_results(page, behavior, sel, site, log, phase="二搜")

        log.emit("scenario", "done", f"final_url={page.current_url()}")

    # ------------------------------------------------------------------ 浏览结果阶段
    def _browse_results(self, page: Page, behavior: BehaviorAdapter,
                        sel: dict[str, Any], site: dict[str, Any],
                        log: RunLog, phase: str = "") -> None:
        """点进 visits_range 条结果，每条读到底再后退；点不到就尝试翻页。"""
        lo, hi = (site.get("visits_range") or [2, 3])[:2]
        target = random.randint(int(lo), int(hi))
        misclick_prob = float(site.get("misclick_prob", 0.2))
        opened = 0
        attempts = 0
        # 以"实际点开 target 条"为目标（翻页/岔路/找不到不算数），attempts 封顶防打转
        while opened < target and attempts < target + 6:
            attempts += 1
            # 在结果列表里向下浏览一段（滚到不同位置→点到不同结果）
            behavior.scroll(page, random.randint(250, 650), log)
            behavior.dwell(log, f"{phase}·浏览结果列表")

            # 随机岔路①：手滑点错 → 加载后退回（不计入正经浏览）
            if random.random() < misclick_prob and self._misclick_detour(page, behavior, log, phase):
                continue
            # 随机岔路②：偶尔先翻一页再看（打破固定顺序）
            if random.random() < 0.15 and self._go_next_page(page, behavior, sel, log):
                page.wait_ready()
                behavior.dwell(log, f"{phase}·下一页载入")
                continue

            if not self._open_visible_result(page, behavior, sel, log):
                # 这一屏没逮到可点结果：先再滚一下找找，仍无才考虑翻页
                behavior.scroll(page, random.randint(350, 700), log)
                behavior.dwell(log, f"{phase}·继续下翻找结果")
                if not self._open_visible_result(page, behavior, sel, log):
                    if self._go_next_page(page, behavior, sel, log):
                        page.wait_ready()
                        behavior.dwell(log, f"{phase}·下一页载入")
                        continue
                    log.emit("scenario", "browse", f"{phase}·无更多可点结果")
                    break
            opened += 1
            page.wait_ready()
            behavior.dwell(log, f"{phase}·详情首屏")
            self._read_article(page, behavior, log)       # 阅读深度随机，不再千篇一律到底
            behavior.dwell(log, f"{phase}·读完准备返回")
            page.back()
            page.wait_ready()
            behavior.dwell(log, f"{phase}·返回结果页")
        log.emit("scenario", "browse", f"{phase}·共点开 {opened} 条结果（目标 {target}）")

    def _misclick_detour(self, page: Page, behavior: BehaviorAdapter,
                         log: RunLog, phase: str = "") -> bool:
        """手滑点错：点视口内一个随机链接，加载后发现点错就退回来。返回是否发生。"""
        try:
            tagged = page.evaluate(_js_mark_random_visible_link("data-vmis"))
        except Exception:
            tagged = None
        if not tagged:
            return False
        # url_before 必须在点击【之前】取：点击会触发导航，取晚了会等于跳转后的
        # 新地址，导致下面误判"没跳走"而不回退，人就卡在错误页面上了。
        url_before = page.current_url()
        if not behavior.click(page, '[data-vmis="1"]', log):
            return False
        log.emit("scenario", "misclick", f"{phase}·手滑点错了")
        page.wait_ready()
        if page.current_url() != url_before:     # 真的跳走了 -> 发现点错，退回
            behavior.dwell(log, f"{phase}·发现点错，退回")
            page.back()
            page.wait_ready()
        behavior.dwell(log, f"{phase}·回到结果页")
        return True

    def _read_article(self, page: Page, behavior: BehaviorAdapter, log: RunLog) -> None:
        """随机阅读深度：读到底 / 读一半就走(偶尔回看) / 快速略读——打破固定滚到底。"""
        roll = random.random()
        if roll < 0.4:
            self._read_to_bottom(page, behavior, log)
        elif roll < 0.8:
            n = random.randint(2, 6)
            for _ in range(n):
                behavior.scroll(page, random.randint(400, 800), log)
                behavior.dwell(log, "阅读")
            if random.random() < 0.4:            # 有时往回看一段
                behavior.scroll(page, -random.randint(200, 500), log)
                behavior.dwell(log, "往回看一段")
            log.emit("scenario", "read", f"读了约 {n} 屏没读完")
        else:
            n = random.randint(1, 3)
            for _ in range(n):
                behavior.scroll(page, random.randint(500, 900), log)
                behavior.dwell(log, "快速扫一眼")
            log.emit("scenario", "read", f"快速略读 {n} 屏")

    def _open_visible_result(self, page: Page, behavior: BehaviorAdapter,
                             sel: dict[str, Any], log: RunLog) -> bool:
        """给"当前视口内可见的第一条结果链接"打标记再点它——比死点 .first 更像人，
        且随滚动位置不同会点到不同结果。逐个候选选择器尝试。"""
        for cand in self._candidates(sel.get("result_link")):
            try:
                tagged = page.evaluate(_js_mark_first_visible(cand, "data-vsim"))
            except Exception:
                tagged = None
            if tagged and behavior.click(page, '[data-vsim="1"]', log):
                log.emit("scenario", "open", f"点开可见结果 ({cand})")
                return True
        return False

    def _go_next_page(self, page: Page, behavior: BehaviorAdapter,
                      sel: dict[str, Any], log: RunLog) -> bool:
        """尝试翻到下一页（尽力而为；next_page 候选全未命中则返回 False）。"""
        for cand in self._candidates(sel.get("next_page")):
            if behavior.click(page, cand, log):
                log.emit("scenario", "page", f"翻到下一页 ({cand})")
                return True
        return False

    def _scroll_to_top(self, page: Page, behavior: BehaviorAdapter,
                       log: RunLog, max_rounds: int = 10) -> None:
        """人手向上滚回页顶（找回顶部搜索框）。浏览后结果页停在很下面，
        顶部搜索框已滚出视口，必须先回顶，否则点到屏幕外负坐标聚焦失败。"""
        for _ in range(max_rounds):
            try:
                y = page.evaluate(_JS_SCROLL_Y)
            except Exception:
                y = None
            if y is None:            # stub / 拿不到 -> 无从判断，直接返回
                return
            if float(y) < 40:
                break
            behavior.scroll(page, -min(1200, int(float(y)) + 100), log)  # 负=上滑
            behavior.dwell(log, "上滑回顶部")
        log.emit("scenario", "top", "回到页顶搜索框")

    def _read_to_bottom(self, page: Page, behavior: BehaviorAdapter,
                        log: RunLog, max_rounds: int = 14) -> None:
        """向下逐段滚动阅读，直到接近底部才停。
        若底部在持续增高（无限加载流），浏览够轮数即停，绝不死循环。"""
        last_h: float | None = None
        growing = 0
        for r in range(max_rounds):
            behavior.scroll(page, random.randint(400, 800), log)
            behavior.dwell(log, "阅读")
            m = None
            try:
                m = page.evaluate(_JS_SCROLL_METRICS)
            except Exception:
                m = None
            if not m or len(m) < 3:      # stub / 拿不到度量 -> 象征性滚几下即停
                if r >= 2:
                    break
                continue
            y, vh, h = float(m[0]), float(m[1]), float(m[2])
            at_bottom = (y + vh) >= (h - 8)
            if at_bottom:
                if last_h is not None and h <= last_h + 4:
                    log.emit("scenario", "read", f"读到底部（{r + 1} 屏）")
                    return
                growing += 1                 # 到底了但页还在长 = 无限加载
                if growing >= 3:
                    log.emit("scenario", "read", "底部持续加载，浏览够即停")
                    return
            last_h = h
        log.emit("scenario", "read", f"滚动达上限 {max_rounds} 屏")

    # ------------------------------------------------------------------ 输入辅助
    @staticmethod
    def _candidates(value: Any) -> list[str]:
        """把 yaml 里的选择器归一成列表：既支持单个字符串也支持候选列表。"""
        if not value:
            return []
        return list(value) if isinstance(value, (list, tuple)) else [value]

    def _enter_query(self, page: Page, behavior: BehaviorAdapter,
                     box_sel: Any, query: str, log: RunLog, *, clear: bool) -> bool:
        """点搜索框 →（可选）清空 → 输入 query。返回是否成功聚焦到某个候选框。"""
        for cand in self._candidates(box_sel):
            if behavior.click(page, cand, log):
                if clear:
                    behavior.clear_field(page, log)
                behavior.type_text(page, query, log)
                behavior.dwell(log, "输入后停顿")
                return True
        return False


SCENARIO = SearchReadReturn()
