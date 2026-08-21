"""通用剧本：浏览 + 搜索。

适配搜索类站点（如百度）。选择器与查询词全部来自 site profile，
换站只需换 sites/*.yaml。
"""
from __future__ import annotations

import random
import time
from typing import Any

from core.interfaces import BehaviorAdapter, Page, Scenario
from core.runlog import RunLog

# auto 模式下"先敲回车"的概率；其余走"直接点按钮"。0.7≈多数人打完就回车。
_ENTER_FIRST_PROB = 0.7


class BrowseAndSearch(Scenario):
    name = "browse_and_search"

    def run(self, page: Page, behavior: BehaviorAdapter, site: dict[str, Any], log: RunLog) -> None:
        sel = site.get("selectors", {}) or {}
        query = site.get("query", "hello")

        # 1) 落地首页
        page.goto(site["base_url"])
        behavior.dwell(log, "首屏观察")

        # 2) 点搜索框、输入查询词
        typed = False
        if "search_box" in sel and behavior.click(page, sel["search_box"], log):
            behavior.type_text(page, query, log)
            behavior.dwell(log, "输入后停顿")
            typed = True

        # 3) 提交搜索
        if typed:
            self._submit(page, behavior, sel, site, log)

        # 4) 浏览结果：滚动几屏、随手停留
        for n in range(site.get("scroll_rounds", 3)):
            behavior.scroll(page, 500, log)
            behavior.dwell(log, f"浏览结果第 {n + 1} 屏")

        log.emit("scenario", "done", f"final_url={page.current_url()}")

    def _submit(self, page: Page, behavior: BehaviorAdapter,
                sel: dict[str, Any], site: dict[str, Any], log: RunLog,
                mode: str | None = None) -> None:
        """提交搜索。mode ∈ {enter, click, auto}；None 时取 site.submit(默认 auto)：
          enter —— 只敲回车；click —— 只点按钮；
          auto  —— 掷骰：多数先回车，回车没让 URL 变就回退去点按钮（自愈）。
        显式 mode 用于调用方比 site 更清楚该怎么提交的场景（如结果页内联搜索框
        没有首页那个大按钮，天然该敲回车）。"""
        mode = (mode or str(site.get("submit", "auto"))).lower()
        has_btn = "submit" in sel

        def click_btn() -> bool:
            """点提交按钮；返回是否真的点到。按钮不存在（如结果页只有别的框）
            则返回 False，交由调用方兜底敲回车 —— 与"回车→点按钮"方向对称。"""
            if has_btn and behavior.click(page, sel["submit"], log):
                behavior.dwell(log, "等结果加载")
                return True
            return False

        def hit_enter() -> None:
            behavior.press_enter(page, log)
            behavior.dwell(log, "等结果加载")

        if mode == "click":
            if not click_btn():
                log.emit("scenario", "submit", "按钮不可点，改敲回车")
                hit_enter()
        elif mode == "enter":
            hit_enter()
        else:  # auto
            if not has_btn or random.random() < _ENTER_FIRST_PROB:
                url_before = page.current_url()
                behavior.press_enter(page, log)
                # 轮询等待导航提交：回车触发的跳转有延迟，过早比较会误判"没生效"
                navigated = self._wait_url_change(page, url_before)
                behavior.dwell(log, "等结果加载")
                if has_btn and not navigated:
                    # 回车后一段时间没见跳转 -> 像个没耐心的人改去点按钮。
                    # click() 会重新定位，若此刻页面其实已跳走则按钮消失、自动跳过。
                    log.emit("scenario", "submit", "回车后未见跳转，改点按钮")
                    if not click_btn():
                        log.emit("scenario", "submit", "按钮也不在，回车已尽力")
            else:  # 掷到"先点按钮"
                if not click_btn():
                    # 按钮不在（结果页二次搜索常如此）-> 兜底回车，保证真的提交
                    log.emit("scenario", "submit", "按钮不可点，改敲回车")
                    hit_enter()

    @staticmethod
    def _wait_url_change(page: Page, url_before: str,
                         timeout: float = 6.0, interval: float = 0.3) -> bool:
        """在 timeout 内轮询 URL 是否变化（判断回车是否真的触发了导航）。
        注意超时要给足：有的站（如百度移动版）回车后走 JS 延迟跳转，
        3s 内还没提交，过短会误判成"回车没生效"而做多余回退。"""
        waited = 0.0
        while waited < timeout:
            if page.current_url() != url_before:
                return True
            time.sleep(interval)
            waited += interval
        return page.current_url() != url_before


SCENARIO = BrowseAndSearch()
