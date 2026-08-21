"""Camoufox 引擎 —— 第 3 档（引擎级反指纹，轴 ①②的浏览器侧）。

基于 Firefox 的反检测浏览器，把指纹伪装做进引擎本身（第一梯队）。它的
sync API 返回一个 Playwright Browser，因此本适配器直接复用 Playwright 的
Page 封装。若 persona.extra 里带有 browserforge 生成的 Fingerprint，则注入
同一份指纹 —— 与上游生成器共用真相源。

需要: pip install camoufox[geoip]  然后  python -m camoufox fetch
"""
from __future__ import annotations

import os
from typing import Any

from core.interfaces import EngineAdapter, NetworkAdapter, Page, Session
from core.persona import Persona
from core.runlog import RunLog

# 复用 playwright 适配器里的 Page 封装与可视光标脚本（Camoufox 产出的就是 Playwright Page）
from .playwright import PlaywrightPage, _CURSOR_JS

_DESKTOP_OS = {"windows", "macos", "linux"}


class CamoufoxSession(Session):
    def __init__(self, cam: Any, browser: Any, page: Any, log: RunLog) -> None:
        self._cam = cam
        self._browser = browser
        self._page = PlaywrightPage(page, log)
        self._log = log

    def page(self) -> Page:
        return self._page

    def close(self) -> None:
        try:
            self._cam.__exit__(None, None, None)
        except Exception:
            pass
        self._log.emit("engine", "close", "camoufox")


class CamoufoxEngine(EngineAdapter):
    name = "camoufox"

    def launch(self, persona: Persona, network: NetworkAdapter, log: RunLog) -> Session:
        try:
            from camoufox.sync_api import Camoufox
        except ModuleNotFoundError as e:
            raise SystemExit(
                "camoufox 未安装。运行：\n"
                "  pip install camoufox[geoip]\n"
                "  python -m camoufox fetch") from e

        headed = os.environ.get("VERISIM_HEADED") is not None
        kwargs: dict[str, Any] = {"headless": not headed, "locale": persona.locale}
        if persona.os in _DESKTOP_OS:
            kwargs["os"] = persona.os

        endpoint = network.endpoint()
        if endpoint:
            kwargs["proxy"] = {"server": endpoint}

        # 持久 profile（路 B）：camoufox 是 Firefox 引擎，profile 与 Chrome 系不互通，
        # 需单独登一份。persistent_context=True 时 cookie 落 user_data_dir，自动续期。
        profile = os.environ.get("VERISIM_PROFILE")
        if profile:
            kwargs["persistent_context"] = True
            kwargs["user_data_dir"] = profile

        # camoufox 是 Firefox 引擎，只接受 Firefox 指纹。给它注入 Chrome 指纹
        # 本身就是自相矛盾（camoufox 会直接拒绝）。仅当 persona 是 firefox 时
        # 才把 browserforge 指纹传入；否则让 camoufox 自生成自洽的 Firefox 指纹。
        fp = persona.extra.get("browserforge_fingerprint")
        used_fp = False
        if fp is not None and persona.browser == "firefox":
            kwargs["fingerprint"] = fp
            used_fp = True
        elif fp is not None:
            log.emit("engine", "warn",
                     f"persona.browser={persona.browser} 非 firefox，"
                     f"改用 camoufox 自生成 Firefox 指纹（camoufox=Firefox 引擎）")

        cam = Camoufox(**kwargs)
        try:
            browser = cam.__enter__()
        except TypeError:
            # 某些版本不接受 fingerprint/os/persistent_context 关键字，去掉可选项后重试
            for k in ("fingerprint", "os", "persistent_context", "user_data_dir"):
                kwargs.pop(k, None)
            cam = Camoufox(**kwargs)
            browser = cam.__enter__()

        # 持久 context 下 __enter__ 返回的是 BrowserContext，可能已带一个空白页；
        # 有则复用，无则新建（临时模式下 browser 也支持 new_page）。
        existing = getattr(browser, "pages", None)
        page = existing[0] if existing else browser.new_page()
        cursor = os.environ.get("VERISIM_CURSOR") is not None
        if cursor:
            try:
                page.add_init_script(_CURSOR_JS)  # 需在导航前注入
            except Exception:
                pass
        log.emit("engine", "launch",
                 f"camoufox (Firefox 反指纹, {'有头可见' if headed else 'headless'}"
                 f"{', 光标可视' if cursor else ''}, "
                 f"network={network.describe()}, "
                 f"browserforge={'yes' if used_fp else 'self-gen'})")
        return CamoufoxSession(cam, browser, page, log)
