"""Playwright 引擎 —— 第 0 档基线（真实浏览器，裸奔）。

按 Persona 设置 UA / 视口 / 语言 / 时区，但不做任何反检测修补：
navigator.webdriver=true、CDP 痕迹、无鼠标轨迹都会暴露。
你的检测器应当轻松识别它。

需要: pip install playwright && playwright install chromium
"""
from __future__ import annotations

import os
from typing import Any

from core.interfaces import BoundingBox, EngineAdapter, NetworkAdapter, Page, Session
from core.persona import Persona
from core.runlog import RunLog

# 可视光标覆盖层：合成鼠标不渲染真实指针，这段脚本监听 mousemove（我们每一步
# 都会派发）在页面上画一个红点 + 橙色拖尾，从而把贝塞尔轨迹"显形"。仅调试用。
_CURSOR_JS = r"""
(() => {
  const NS = '__verisim_cursor__';
  if (window[NS]) return; window[NS] = true;
  const ensureDot = () => {
    if (!document.body) return null;
    let d = document.getElementById(NS);
    if (!d) {
      d = document.createElement('div'); d.id = NS;
      d.style.cssText = 'position:fixed;z-index:2147483647;width:16px;height:16px;'
        + 'margin:-8px 0 0 -8px;border-radius:50%;background:rgba(255,40,40,.85);'
        + 'border:2px solid #fff;box-shadow:0 0 6px rgba(0,0,0,.5);'
        + 'pointer-events:none;left:-100px;top:-100px;';
      document.body.appendChild(d);
    }
    return d;
  };
  const trail = (x, y) => {
    if (!document.body) return;
    const t = document.createElement('div');
    t.style.cssText = 'position:fixed;z-index:2147483646;width:6px;height:6px;'
      + 'margin:-3px 0 0 -3px;border-radius:50%;background:rgba(255,120,0,.7);'
      + 'pointer-events:none;left:' + x + 'px;top:' + y + 'px;'
      + 'transition:opacity .6s linear;';
    document.body.appendChild(t);
    requestAnimationFrame(() => { t.style.opacity = '0'; });
    setTimeout(() => t.remove(), 650);
  };
  document.addEventListener('mousemove', (e) => {
    const d = ensureDot();
    if (d) { d.style.left = e.clientX + 'px'; d.style.top = e.clientY + 'px'; }
    trail(e.clientX, e.clientY);
  }, true);
})();
"""


class PlaywrightPage(Page):
    def __init__(self, pw_page: Any, log: RunLog) -> None:
        self._p = pw_page
        self._log = log

    def goto(self, url: str) -> None:
        self._p.goto(url, wait_until="domcontentloaded")
        self._log.emit("engine", "goto", url)

    def locate(self, selector: str) -> BoundingBox | None:
        try:
            loc = self._p.locator(selector).first
            box = loc.bounding_box(timeout=2500)
        except Exception:
            box = None
        if not box:
            self._log.emit("engine", "locate", f"{selector} -> MISS")
            return None
        self._log.emit("engine", "locate",
                       f"{selector} -> ({box['x']:.0f},{box['y']:.0f})")
        return BoundingBox(box["x"], box["y"], box["width"], box["height"])

    def mouse_move(self, x: float, y: float) -> None:
        self._p.mouse.move(x, y)

    def mouse_down(self) -> None:
        self._p.mouse.down()

    def mouse_up(self) -> None:
        self._p.mouse.up()

    def key_press(self, char: str) -> None:
        self._p.keyboard.type(char)

    def press_key(self, name: str) -> None:
        self._p.keyboard.press(name)

    def scroll_by(self, dx: float, dy: float) -> None:
        self._p.mouse.wheel(dx, dy)

    def evaluate(self, script: str) -> Any:
        return self._p.evaluate(script)

    def back(self) -> None:
        try:
            self._p.go_back(wait_until="domcontentloaded")
        except Exception:
            try:
                self._p.evaluate("() => window.history.back()")
            except Exception:
                pass
        self._log.emit("engine", "back", self._p.url)

    def wait_ready(self, timeout: float = 8.0) -> None:
        # load 给足超时；networkidle 只等较短一截——长轮询/广告站点永不 idle，
        # 死等会把每步拖到满超时。已 load 即基本可用，networkidle 是锦上添花。
        try:
            self._p.wait_for_load_state("load", timeout=int(timeout * 1000))
        except Exception:
            pass
        try:
            self._p.wait_for_load_state("networkidle", timeout=int(min(timeout, 3.0) * 1000))
        except Exception:
            pass
        self._log.emit("engine", "ready", "页面稳定")

    def current_url(self) -> str:
        return self._p.url

    def cookies(self) -> list[Any] | None:
        """读取 context 全部 cookie（Playwright 已含 name/domain 字段）。"""
        try:
            return self._p.context.cookies()
        except Exception:
            return None

    def viewport(self) -> tuple[int, int]:
        vp = self._p.viewport_size or {}
        return vp.get("width", 0), vp.get("height", 0)


class PlaywrightSession(Session):
    def __init__(self, pw, browser, context, page, log: RunLog) -> None:
        # 持久 profile 走 launch_persistent_context，没有独立 browser 对象（browser=None）
        self._pw, self._browser, self._context = pw, browser, context
        self._page = PlaywrightPage(page, log)
        self._log = log

    def page(self) -> Page:
        return self._page

    def close(self) -> None:
        closers = [self._context.close]
        if self._browser is not None:      # 临时 context 才有独立 browser 要关
            closers.append(self._browser.close)
        closers.append(self._pw.stop)
        for closer in closers:
            try:
                closer()
            except Exception:
                pass
        self._log.emit("engine", "close", "playwright")


class PlaywrightEngine(EngineAdapter):
    name = "playwright"

    def launch(self, persona: Persona, network: NetworkAdapter, log: RunLog) -> Session:
        try:
            from playwright.sync_api import sync_playwright
        except ModuleNotFoundError as e:
            raise SystemExit(
                "playwright 未安装。运行：\n"
                "  pip install playwright\n"
                "  playwright install chromium\n"
                "或先用零依赖自检栈：python run.py --stack stub ...") from e

        pw = sync_playwright().start()
        proxy = None
        endpoint = network.endpoint()
        if endpoint:
            proxy = {"server": endpoint}
        headed = os.environ.get("VERISIM_HEADED") is not None
        profile = os.environ.get("VERISIM_PROFILE")  # 持久 profile 目录（路 B）

        # context 选项两条路共用：临时 context 与持久 context 都吃这批参数
        ctx_kwargs = dict(
            user_agent=persona.ua_string,
            locale=persona.locale,
            timezone_id=persona.timezone,
            viewport={"width": persona.screen.width, "height": persona.screen.height},
            device_scale_factor=persona.screen.dpr,
            is_mobile=persona.is_mobile,
            has_touch=persona.touch,
        )

        if profile:
            # 路 B：cookie 直接读写到这个目录，登一次以后自动带登录态起来。
            # launch_persistent_context 直接返回 context（无独立 browser）。
            context = pw.chromium.launch_persistent_context(
                profile, headless=not headed, proxy=proxy, **ctx_kwargs)
            browser = None
            page = context.pages[0] if context.pages else context.new_page()
        else:
            browser = pw.chromium.launch(headless=not headed, proxy=proxy)
            context = browser.new_context(**ctx_kwargs)
            page = context.new_page()

        cursor = os.environ.get("VERISIM_CURSOR") is not None
        if cursor:
            context.add_init_script(_CURSOR_JS)  # 每次导航都自动注入
        log.emit("engine", "launch",
                 f"playwright chromium ({'有头可见' if headed else 'headless'}"
                 f"{', 光标可视' if cursor else ''}, network={network.describe()}"
                 f"{', profile=' + profile if profile else ''})")
        return PlaywrightSession(pw, browser, context, page, log)
