"""Stub 引擎 —— 零依赖，不启动真实浏览器。

只把每个低级原语记进 RunLog，用来验证整条链路（Persona → 校验 → 组装 →
剧本 → RunLog）在不装任何东西的情况下就能跑通。它是架构自检工具，
不是反检测工具。
"""
from __future__ import annotations

import hashlib
from typing import Any

from core.interfaces import BoundingBox, EngineAdapter, NetworkAdapter, Page, Session
from core.persona import Persona
from core.runlog import RunLog


class StubPage(Page):
    def __init__(self, persona: Persona, log: RunLog) -> None:
        self._persona = persona
        self._log = log
        self._url = "about:blank"
        self._w, self._h = persona.screen.width, persona.screen.height

    def goto(self, url: str) -> None:
        self._url = url
        self._log.emit("engine", "goto", url)

    def locate(self, selector: str) -> BoundingBox | None:
        # 由选择器散列出一个稳定的伪坐标，纯粹为让链路可跑通
        h = int(hashlib.md5(selector.encode()).hexdigest(), 16)
        x = h % max(1, self._w - 120)
        y = (h // 7) % max(1, self._h - 40)
        self._log.emit("engine", "locate", f"{selector} -> ({x},{y})")
        return BoundingBox(x, y, 120, 32)

    def mouse_move(self, x: float, y: float) -> None:
        self._log.emit("engine", "mouse_move", f"({x:.0f},{y:.0f})")

    def mouse_down(self) -> None:
        self._log.emit("engine", "mouse_down")

    def mouse_up(self) -> None:
        self._log.emit("engine", "mouse_up")

    def key_press(self, char: str) -> None:
        self._log.emit("engine", "key_press", repr(char))

    def press_key(self, name: str) -> None:
        self._log.emit("engine", "press_key", name)

    def scroll_by(self, dx: float, dy: float) -> None:
        self._log.emit("engine", "scroll_by", f"({dx:.0f},{dy:.0f})")

    def evaluate(self, script: str) -> Any:
        return None

    def back(self) -> None:
        self._log.emit("engine", "back", self._url)

    def wait_ready(self, timeout: float = 8.0) -> None:
        self._log.emit("engine", "ready", "页面稳定")

    def current_url(self) -> str:
        return self._url

    def viewport(self) -> tuple[int, int]:
        return self._w, self._h


class StubSession(Session):
    def __init__(self, page: StubPage) -> None:
        self._page = page

    def page(self) -> Page:
        return self._page

    def close(self) -> None:
        self._page._log.emit("engine", "close", "stub")


class StubEngine(EngineAdapter):
    name = "stub"

    def launch(self, persona: Persona, network: NetworkAdapter, log: RunLog) -> Session:
        log.emit("engine", "launch", f"stub (network={network.describe()})")
        return StubSession(StubPage(persona, log))
