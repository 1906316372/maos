"""登录态知乎全流程拟真剧本 —— 一整段"登录后刷知乎"的真人会话：

  1) 落地首页 + 登录态自检（cookie 地基真相优先）
  2) 刷信息流：滚动预热 → 逐条点进文章、随机深度阅读、退出返回（去重不重复点）
  3) 搜索热点：回首页 → 搜索框输入热词 → 提交 → 浏览结果 → 点进读 → 退出

打开文章/结果用"hover 到元素（留下拟人红点轨迹）+ 提取 href + 同标签 goto"：
知乎是 SPA，直接点标题会开新标签导致标签页跟丢、back() 退到 about:blank；
改走 goto 后导航可靠、back() 正常回列表，同时鼠标轨迹照样可见。

阅读深度/提交自愈/回顶等机件继承自 search_read_return，跨站复用。
选择器与热词全部来自 sites/zhihu.yaml，换站/换词只改 yaml。
"""
from __future__ import annotations

import random
from typing import Any

from core.interfaces import BehaviorAdapter, Page
from core.loginstate import is_logged_in
from core.runlog import RunLog

from .search_read_return import SearchReadReturn, _js_mark_first_visible


class BrowseFeed(SearchReadReturn):
    name = "browse_feed"

    def run(self, page: Page, behavior: BehaviorAdapter,
            site: dict[str, Any], log: RunLog) -> None:
        sel = site.get("selectors", {}) or {}

        # 1) 落地首页 + 登录态自检
        page.goto(site["base_url"])
        page.wait_ready()
        behavior.dwell(log, "首屏观察")

        state = is_logged_in(page, sel.get("login_check"),
                             auth_cookie=site.get("auth_cookie"),
                             login_url_marker=site.get("login_url_marker"))
        if state is True:
            log.emit("scenario", "login", "✓ 登录态正常")
        elif state is False:
            log.emit("scenario", "login", "⚠ 会话已过期/未登录——请重新登录")
            print("\n⚠ 检测到未登录状态。请重新登录后再跑：")
            print("   python run.py --login --profile <profile> --stack <栈> "
                  "--persona <身份> --site zhihu\n")

        seen: set[str] = set()  # 已读文章 href，跨"信息流+搜索"去重

        # 2) 刷信息流
        self._browse_feed(page, behavior, sel, site, log, seen)

        # 3) 搜索热点
        self._search_journey(page, behavior, sel, site, log, seen)

        log.emit("scenario", "done", f"final_url={page.current_url()}")

    # ------------------------------------------------------------------ 信息流
    def _browse_feed(self, page: Page, behavior: BehaviorAdapter,
                     sel: dict[str, Any], site: dict[str, Any],
                     log: RunLog, seen: set[str]) -> None:
        # 预热：先随手滚几屏看看
        step = int(site.get("scroll_step", 600))
        for n in range(int(site.get("warmup_scrolls", 2))):
            behavior.scroll(page, step, log)
            behavior.dwell(log, f"读第 {n + 1} 屏")

        lo, hi = (site.get("visits_range") or [2, 3])[:2]
        target = random.randint(int(lo), int(hi))
        opened, attempts = 0, 0
        while opened < target and attempts < target + 10:
            attempts += 1
            behavior.scroll(page, random.randint(300, 700), log)
            behavior.dwell(log, "浏览信息流")
            if not self._open_visible(page, behavior, sel.get("feed"), log, "data-vfeed", seen):
                behavior.scroll(page, random.randint(400, 800), log)
                behavior.dwell(log, "继续下滑加载")
                if not self._open_visible(page, behavior, sel.get("feed"), log, "data-vfeed", seen):
                    log.emit("scenario", "browse", "本屏未逮到新条目，继续下刷")
                    continue
            opened += 1
            page.wait_ready()
            behavior.dwell(log, "文章首屏")
            self._read_article(page, behavior, log)   # 随机阅读深度
            behavior.dwell(log, "读完准备返回")
            page.back()
            page.wait_ready()
            behavior.dwell(log, "返回信息流")
        log.emit("scenario", "browse", f"信息流共点开 {opened} 条（目标 {target}）")

    # ------------------------------------------------------------------ 搜索热点
    def _search_journey(self, page: Page, behavior: BehaviorAdapter,
                        sel: dict[str, Any], site: dict[str, Any],
                        log: RunLog, seen: set[str]) -> None:
        box = sel.get("search_box")
        query = site.get("query")
        if not box or not query:
            log.emit("scenario", "search", "未配置 search_box/query，跳过搜索")
            return

        # 回首页拿到搜索框
        page.goto(site["base_url"])
        page.wait_ready()
        behavior.dwell(log, "回首页准备搜索")
        self._scroll_to_top(page, behavior, log)

        if not self._enter_query(page, behavior, box, query, log, clear=False):
            log.emit("scenario", "search", "搜索框未命中，跳过搜索")
            return
        log.emit("scenario", "search", f"搜索热词『{query}』")
        self._submit(page, behavior, sel, site, log, mode="enter")
        page.wait_ready()
        behavior.dwell(log, "搜索结果首屏")

        lo, hi = (site.get("search_visits") or [1, 2])[:2]
        target = random.randint(int(lo), int(hi))
        opened, attempts = 0, 0
        while opened < target and attempts < target + 8:
            attempts += 1
            behavior.scroll(page, random.randint(300, 650), log)
            behavior.dwell(log, "浏览搜索结果")
            if not self._open_visible(page, behavior, sel.get("result_link"), log, "data-vres", seen):
                log.emit("scenario", "search", "本屏未逮到新结果，继续下刷")
                continue
            opened += 1
            page.wait_ready()
            behavior.dwell(log, "结果首屏")
            self._read_article(page, behavior, log)
            behavior.dwell(log, "读完准备返回")
            page.back()
            page.wait_ready()
            behavior.dwell(log, "返回结果页")
        log.emit("scenario", "search", f"搜索『{query}』共点开 {opened} 条结果")

    # ------------------------------------------------------------------ 通用：可靠打开
    def _open_visible(self, page: Page, behavior: BehaviorAdapter,
                      cands: Any, log: RunLog, tag: str, seen: set[str]) -> bool:
        """标记视口内第一条可见候选 → 提取 href → hover（留轨迹）→ goto（可靠同标签打开）。
        已读过的 href 跳过（去重）。逐个候选选择器尝试，全未命中返回 False。"""
        for cand in self._candidates(cands):
            try:
                tagged = page.evaluate(_js_mark_first_visible(cand, tag))
            except Exception:
                tagged = None
            if not tagged:
                continue
            href = self._marked_href(page, tag)
            if href and href in seen:
                continue  # 这条读过了，换下一屏
            behavior.hover(page, f"[{tag}]", log)   # 拟人移动到条目（红点轨迹）
            if href:
                seen.add(href)
                page.goto(href)                      # 同标签可靠导航
                log.emit("scenario", "open", f"打开 ({cand}) → {href[:70]}")
                return True
            # 拿不到 href（非 <a>）→ 退回真点击
            if behavior.click(page, f"[{tag}]", log):
                log.emit("scenario", "open", f"点开 ({cand})")
                return True
        return False

    @staticmethod
    def _marked_href(page: Page, tag: str) -> str | None:
        """取被标记元素（或其最近的 <a> 祖先）的绝对 href。"""
        js = ("(function(){var e=document.querySelector('[" + tag + "]');"
              "if(!e)return null;var a=e.closest('a')||e;return a.href||null;})()")
        try:
            return page.evaluate(js)
        except Exception:
            return None


SCENARIO = BrowseFeed()
