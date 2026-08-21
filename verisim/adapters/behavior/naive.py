"""Naive 行为 —— 第 0 档基线的行为层：瞬移、无轨迹、精确命中中心、固定间隔。

刻意"不像人"，用来对照拟人行为库（ghost-cursor / HumanCursor）。
你的行为检测应当在这一层把它抓出来。
"""
from __future__ import annotations

import time

from core.interfaces import BehaviorAdapter, Page
from core.runlog import RunLog


class NaiveBehavior(BehaviorAdapter):
    name = "naive"

    def click(self, page: Page, selector: str, log: RunLog) -> bool:
        box = page.locate(selector)
        if box is None:
            log.emit("behavior", "click", f"{selector} (未命中，跳过)")
            return False
        cx, cy = box.center()                 # 精确点在正中心 —— 人类不会
        page.mouse_move(cx, cy)               # 瞬移，无中间轨迹点
        page.mouse_down()
        page.mouse_up()
        log.emit("behavior", "click", f"{selector} @({cx:.0f},{cy:.0f})")
        return True

    def type_text(self, page: Page, text: str, log: RunLog) -> None:
        for ch in text:
            page.key_press(ch)                # 无按键间随机延迟
        log.emit("behavior", "type", f"{len(text)} chars")

    def press_enter(self, page: Page, log: RunLog) -> None:
        page.press_key("Enter")               # 瞬敲，无停顿
        log.emit("behavior", "enter", "回车提交")

    def clear_field(self, page: Page, log: RunLog, count: int = 12) -> None:
        for _ in range(count):                # 无间隔连删
            page.press_key("Backspace")
        log.emit("behavior", "clear", f"退格 {count} 次")

    def scroll(self, page: Page, amount: int, log: RunLog) -> None:
        page.scroll_by(0, amount)             # 一次性到位，无缓动
        log.emit("behavior", "scroll", f"dy={amount}")

    def dwell(self, log: RunLog, reason: str = "") -> None:
        time.sleep(0.1)                       # 固定极短停留 —— 无人类方差
        log.emit("behavior", "dwell", reason or "fixed 0.1s")
