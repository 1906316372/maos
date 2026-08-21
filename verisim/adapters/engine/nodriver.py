"""nodriver 引擎 —— 第 2 档（补环境轴 ①，配 human 行为补 ③）。

undetected-chromedriver 的继任者：不走 WebDriver、CDP 直连，天生比
"Playwright + stealth" 更难检测。nodriver 是纯异步的，这里用一个持有的
事件循环把它桥接成 Verisim 的同步 Page 接口；低级原语走 CDP Input 域与
JS，避免依赖 nodriver 版本间不稳定的高层元素 API。

需要: pip install nodriver
"""
from __future__ import annotations

import asyncio
import json
import os
import time
from typing import Any

from core.interfaces import BoundingBox, EngineAdapter, NetworkAdapter, Page, Session
from core.persona import Persona
from core.runlog import RunLog


def _unwrap(v: Any) -> Any:
    """把 nodriver evaluate 默认返回里的 CDP 值描述还原成纯 Python。

    nodriver 0.50 对标量（bool/number）会直接给值，但对**数组/对象**只给一层
    `{'type':'number','value':10}` 这样的值描述列表，不再深挖。BoundingBox(*rect)
    或 f"{rect[0]:.0f}" 拿到 dict 就崩。这里递归还原：{type,value} → value，
    列表逐个还原，其余原样返回。让 locate/evaluate 的数组返回稳定成纯值。
    """
    if isinstance(v, dict):
        if "value" in v and "type" in v:
            return _unwrap(v["value"])
        return {k: _unwrap(x) for k, x in v.items()}
    if isinstance(v, list):
        return [_unwrap(x) for x in v]
    return v


class _Loop:
    """持有一个事件循环，把协程同步跑到完成。"""

    def __init__(self) -> None:
        self.loop = asyncio.new_event_loop()

    def run(self, coro):
        return self.loop.run_until_complete(coro)

    def close(self) -> None:
        try:
            self.loop.close()
        except Exception:
            pass


class NodriverPage(Page):
    def __init__(self, loop: _Loop, tab: Any, persona: Persona, log: RunLog,
                 inject_cursor: bool = False) -> None:
        self._loop = loop
        self._tab = tab
        self._persona = persona
        self._log = log
        self._pos = (0.0, 0.0)  # CDP 的 down/up 需坐标，沿用最近一次 move
        self._inject_cursor = inject_cursor
        import nodriver as uc
        self._cdp = uc.cdp

    def _ensure_cursor(self) -> None:
        """在当前文档注入可视光标脚本（防重复，导航后重注一次即可）。"""
        if not self._inject_cursor:
            return
        try:
            from .playwright import _CURSOR_JS
            self._loop.run(self._tab.evaluate(_CURSOR_JS))
        except Exception:
            pass

    def goto(self, url: str) -> None:
        self._loop.run(self._tab.get(url))
        self._ensure_cursor()  # 新文档需重注光标层
        self._log.emit("engine", "goto", url)

    def locate(self, selector: str) -> BoundingBox | None:
        expr = (
            "(function(){var e=document.querySelector(%s);"
            "if(!e)return null;var r=e.getBoundingClientRect();"
            "return [r.x,r.y,r.width,r.height];})()" % json.dumps(selector)
        )
        rect = _unwrap(self._loop.run(self._tab.evaluate(expr)))
        if not rect:
            self._log.emit("engine", "locate", f"{selector} -> MISS")
            return None
        rect = [float(x) for x in rect]  # 归一后是纯数值列表
        self._log.emit("engine", "locate", f"{selector} -> ({rect[0]:.0f},{rect[1]:.0f})")
        return BoundingBox(*rect)

    def mouse_move(self, x: float, y: float) -> None:
        self._pos = (x, y)
        self._loop.run(self._tab.send(
            self._cdp.input_.dispatch_mouse_event(type_="mouseMoved", x=x, y=y)))

    def mouse_down(self) -> None:
        x, y = self._pos
        self._loop.run(self._tab.send(self._cdp.input_.dispatch_mouse_event(
            type_="mousePressed", x=x, y=y,
            button=self._cdp.input_.MouseButton.LEFT, buttons=1, click_count=1)))

    def mouse_up(self) -> None:
        x, y = self._pos
        self._loop.run(self._tab.send(self._cdp.input_.dispatch_mouse_event(
            type_="mouseReleased", x=x, y=y,
            button=self._cdp.input_.MouseButton.LEFT, buttons=1, click_count=1)))

    def key_press(self, char: str) -> None:
        self._loop.run(self._tab.send(self._cdp.input_.insert_text(text=char)))

    # 命名键的 CDP 参数表（键名 -> (code, windowsVirtualKeyCode, text)）
    _NAMED_KEYS = {
        "Enter": ("Enter", 13, "\r"),
        "Tab":   ("Tab", 9, "\t"),
        "Escape": ("Escape", 27, ""),
        "Backspace": ("Backspace", 8, ""),
    }

    def press_key(self, name: str) -> None:
        code, vk, text = self._NAMED_KEYS.get(name, (name, 0, ""))
        di = self._cdp.input_.dispatch_key_event
        self._loop.run(self._tab.send(di(
            type_="keyDown", key=name, code=code,
            windows_virtual_key_code=vk, text=text)))
        self._loop.run(self._tab.send(di(
            type_="keyUp", key=name, code=code,
            windows_virtual_key_code=vk)))

    def wait_ready(self, timeout: float = 8.0) -> None:
        waited = 0.0
        while waited < timeout:
            try:
                st = self._loop.run(self._tab.evaluate("document.readyState"))
            except Exception:
                st = None
            if st == "complete":
                break
            time.sleep(0.15)
            waited += 0.15
        self._log.emit("engine", "ready", "页面稳定")

    def scroll_by(self, dx: float, dy: float) -> None:
        self._loop.run(self._tab.evaluate(f"window.scrollBy({dx},{dy})"))

    def evaluate(self, script: str) -> Any:
        # _unwrap：nodriver 对数组/对象返回只给一层 CDP 值描述，递归还原成纯值，
        # 否则 _read_to_bottom 的 [scrollY,vh,h] 这类数组返回会是 dict 列表。
        return _unwrap(self._loop.run(self._tab.evaluate(f"({script})")))

    def back(self) -> None:
        try:
            self._loop.run(self._tab.back())
        except Exception:
            try:
                self._loop.run(self._tab.evaluate("window.history.back()"))
            except Exception:
                pass
        self._ensure_cursor()  # 后退到的也是新文档，重注光标层
        self._log.emit("engine", "back", self.current_url())

    def current_url(self) -> str:
        try:
            return self._loop.run(self._tab.evaluate("location.href"))
        except Exception:
            return ""

    def cookies(self) -> list[dict[str, Any]] | None:
        """经 CDP 读取全部 cookie（含 httpOnly，如知乎 z_c0）。归一成 name/domain 字典。"""
        try:
            raw = self._loop.run(self._tab.send(self._cdp.network.get_all_cookies()))
        except Exception:
            return None
        out: list[dict[str, Any]] = []
        for ck in raw or []:
            name = getattr(ck, "name", None)
            domain = getattr(ck, "domain", None)
            if name is not None:
                out.append({"name": name, "domain": domain})
        return out

    def viewport(self) -> tuple[int, int]:
        return self._persona.screen.width, self._persona.screen.height


class NodriverSession(Session):
    def __init__(self, loop: _Loop, browser: Any, page: NodriverPage, log: RunLog,
                 cookie_file: str | None = None) -> None:
        self._loop = loop
        self._browser = browser
        self._page = page
        self._log = log
        self._cookie_file = cookie_file

    def page(self) -> Page:
        return self._page

    def close(self) -> None:
        # 关键：用 nodriver 自带的 CookieJar 显式保存会话 cookie 到文件。
        # nodriver 带 user_data_dir 时不会触发 Chrome 把 cookie Flush 进 profile 的
        # SQLite（实测两次登录磁盘都是 0 条），直接 stop() 又是硬杀；改由 cookies.save()
        # 经 CDP 主动导出，绕开落盘时机问题，稳。启动时再 load() 回来即恢复登录态。
        if self._cookie_file:
            try:
                self._loop.run(self._browser.cookies.save(self._cookie_file))
                self._log.emit("engine", "cookies", f"已保存会话 cookie → {self._cookie_file}")
            except Exception as e:
                self._log.emit("engine", "warn", f"保存 cookie 失败: {e}")
        try:
            stop = self._browser.stop()
            if asyncio.iscoroutine(stop):
                self._loop.run(stop)
        except Exception:
            pass
        self._loop.close()
        self._log.emit("engine", "close", "nodriver")


class NodriverEngine(EngineAdapter):
    name = "nodriver"

    def launch(self, persona: Persona, network: NetworkAdapter, log: RunLog) -> Session:
        try:
            import nodriver as uc
        except ModuleNotFoundError as e:
            raise SystemExit(
                "nodriver 未安装。运行：\n  pip install nodriver") from e

        args = [
            f"--user-agent={persona.ua_string}",
            f"--window-size={persona.screen.width},{persona.screen.height}",
            f"--lang={persona.locale}",
        ]
        endpoint = network.endpoint()
        if endpoint:
            args.append(f"--proxy-server={endpoint}")

        headed = os.environ.get("VERISIM_HEADED") is not None  # --login/--headed 需看得见窗口
        profile = os.environ.get("VERISIM_PROFILE")            # 持久 profile 目录（路 B）
        start_kwargs: dict[str, Any] = {"headless": not headed, "browser_args": args}
        if profile:
            # 登一次后 cookie 落这个目录，之后自动带登录态；nodriver 原生支持 user_data_dir
            start_kwargs["user_data_dir"] = profile

        loop = _Loop()
        browser = loop.run(uc.start(**start_kwargs))

        # 会话 cookie 文件放在 profile 目录内；启动时若已存在则 load 回来恢复登录态。
        cookie_file = os.path.join(profile, "verisim_cookies.dat") if profile else None
        if cookie_file and os.path.exists(cookie_file):
            try:
                loop.run(browser.cookies.load(cookie_file))
                log.emit("engine", "cookies", f"已载入会话 cookie ← {cookie_file}")
            except Exception as e:
                log.emit("engine", "warn", f"载入 cookie 失败: {e}")

        tab = loop.run(browser.get("about:blank"))

        # 可视光标覆盖层：合成鼠标走 CDP，不动真实指针；注入脚本监听 mousemove，
        # 在页面上画红点+橙色拖尾把轨迹"显形"。之前只有 playwright 注入，nodriver 漏了。
        # nodriver 的 add_script_to_evaluate_on_new_document 实测不生效，改由 Page 在
        # 每次导航后直接 evaluate 注入（脚本自带防重复，重注无害）。
        cursor = os.environ.get("VERISIM_CURSOR") is not None
        page = NodriverPage(loop, tab, persona, log, inject_cursor=cursor)
        log.emit("engine", "launch",
                 f"nodriver ({'有头可见' if headed else 'headless'}"
                 f"{', 光标可视' if cursor else ''}, "
                 f"network={network.describe()}"
                 f"{', profile=' + profile if profile else ''})")
        return NodriverSession(loop, browser, page, log, cookie_file)
