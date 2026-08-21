"""undetected-chromedriver 引擎 —— 第 1 档（补环境轴 ①）。

抹除 navigator.webdriver 等自动化痕迹，绕过常见指纹检测；但**不含行为层**，
配 naive 行为时鼠标仍瞬移、无轨迹。用来验证：只查指纹的检测器会失守，
而查行为的检测器应在此把它抓出来。

需要: pip install undetected-chromedriver selenium
"""
from __future__ import annotations

import glob
import os
import re
from typing import Any

from core.interfaces import BoundingBox, EngineAdapter, NetworkAdapter, Page, Session
from core.persona import Persona
from core.runlog import RunLog


def _detect_chrome_major() -> int | None:
    """探测已装 Chrome 的主版本号，供 uc 对齐 chromedriver。

    Chrome 会在安装目录下建以版本号命名的子文件夹（如 151.0.7922.140），
    取最大的主版本。跨平台尽力而为，失败返回 None。
    """
    candidates = [
        os.path.expandvars(r"%ProgramFiles%\Google\Chrome\Application"),
        os.path.expandvars(r"%ProgramFiles(x86)%\Google\Chrome\Application"),
        os.path.expandvars(r"%LocalAppData%\Google\Chrome\Application"),
        "/Applications/Google Chrome.app/Contents/Frameworks/Google Chrome Framework.framework/Versions",
        "/opt/google/chrome",
    ]
    majors: list[int] = []
    for base in candidates:
        for entry in glob.glob(os.path.join(base, "*")):
            m = re.match(r"(\d+)\.\d+\.\d+", os.path.basename(entry))
            if m:
                majors.append(int(m.group(1)))
    return max(majors) if majors else None


class SeleniumPage(Page):
    def __init__(self, driver: Any, log: RunLog) -> None:
        self._d = driver
        self._log = log
        from selenium.webdriver.common.actions.action_builder import ActionBuilder
        from selenium.webdriver.common.actions.mouse_button import MouseButton
        self._ActionBuilder = ActionBuilder
        self._MouseButton = MouseButton

    def goto(self, url: str) -> None:
        self._d.get(url)
        self._log.emit("engine", "goto", url)

    def locate(self, selector: str) -> BoundingBox | None:
        rect = self._d.execute_script(
            "var e=document.querySelector(arguments[0]);"
            "if(!e)return null;var r=e.getBoundingClientRect();"
            "return [r.x,r.y,r.width,r.height];", selector)
        if not rect:
            self._log.emit("engine", "locate", f"{selector} -> MISS")
            return None
        self._log.emit("engine", "locate", f"{selector} -> ({rect[0]:.0f},{rect[1]:.0f})")
        return BoundingBox(*rect)

    def mouse_move(self, x: float, y: float) -> None:
        ab = self._ActionBuilder(self._d)
        ab.pointer_action.move_to_location(int(x), int(y))
        ab.perform()

    def mouse_down(self) -> None:
        ab = self._ActionBuilder(self._d)
        ab.pointer_action.pointer_down(self._MouseButton.LEFT)
        ab.perform()

    def mouse_up(self) -> None:
        ab = self._ActionBuilder(self._d)
        ab.pointer_action.pointer_up(self._MouseButton.LEFT)
        ab.perform()

    def key_press(self, char: str) -> None:
        self._d.switch_to.active_element.send_keys(char)

    def press_key(self, name: str) -> None:
        from selenium.webdriver.common.keys import Keys
        key = getattr(Keys, name.upper(), name)  # "Enter" -> Keys.ENTER
        self._d.switch_to.active_element.send_keys(key)

    def scroll_by(self, dx: float, dy: float) -> None:
        self._d.execute_script("window.scrollBy(arguments[0],arguments[1]);", dx, dy)

    def evaluate(self, script: str) -> Any:
        return self._d.execute_script(f"return ({script});")

    def back(self) -> None:
        try:
            self._d.back()
        except Exception:
            try:
                self._d.execute_script("window.history.back();")
            except Exception:
                pass
        self._log.emit("engine", "back", self._d.current_url)

    def wait_ready(self, timeout: float = 8.0) -> None:
        try:
            from selenium.webdriver.support.ui import WebDriverWait
            WebDriverWait(self._d, timeout).until(
                lambda d: d.execute_script("return document.readyState") == "complete")
        except Exception:
            pass
        self._log.emit("engine", "ready", "页面稳定")

    def current_url(self) -> str:
        return self._d.current_url

    def cookies(self) -> list[dict[str, Any]] | None:
        """Selenium 的 get_cookies 已返回含 name/domain 的字典列表。"""
        try:
            return self._d.get_cookies()
        except Exception:
            return None

    def viewport(self) -> tuple[int, int]:
        size = self._d.get_window_size()
        return size["width"], size["height"]


class SeleniumSession(Session):
    def __init__(self, driver: Any, log: RunLog) -> None:
        self._d = driver
        self._page = SeleniumPage(driver, log)
        self._log = log

    def page(self) -> Page:
        return self._page

    def close(self) -> None:
        try:
            self._d.quit()
        except Exception:
            pass
        self._log.emit("engine", "close", "undetected-chromedriver")


class UndetectedChromeEngine(EngineAdapter):
    name = "undetected"

    def launch(self, persona: Persona, network: NetworkAdapter, log: RunLog) -> Session:
        try:
            import undetected_chromedriver as uc
        except ModuleNotFoundError as e:
            raise SystemExit(
                "undetected-chromedriver 未安装。运行：\n"
                "  pip install undetected-chromedriver selenium") from e

        opts = uc.ChromeOptions()
        opts.add_argument(f"--user-agent={persona.ua_string}")
        opts.add_argument(f"--window-size={persona.screen.width},{persona.screen.height}")
        opts.add_argument(f"--lang={persona.locale}")
        endpoint = network.endpoint()
        if endpoint:
            opts.add_argument(f"--proxy-server={endpoint}")

        headed = os.environ.get("VERISIM_HEADED") is not None  # --login/--headed 需看得见窗口
        profile = os.environ.get("VERISIM_PROFILE")            # 持久 profile 目录（路 B）
        extra: dict[str, Any] = {}
        if profile:
            # 登一次后 cookie 落这个目录，之后自动带登录态起来
            extra["user_data_dir"] = profile

        major = _detect_chrome_major()
        try:
            driver = uc.Chrome(options=opts, headless=not headed, version_main=major, **extra)
        except Exception as e:
            # 版本对齐失败时，退回让 uc 自行探测
            log.emit("engine", "warn", f"version_main={major} 启动失败，回退自动探测: {e}")
            driver = uc.Chrome(options=opts, headless=not headed, **extra)

        # 尽力用 CDP 覆盖时区，避免与代理出口地不一致
        try:
            driver.execute_cdp_cmd("Emulation.setTimezoneOverride",
                                   {"timezoneId": persona.timezone})
        except Exception:
            pass

        log.emit("engine", "launch",
                 f"undetected-chromedriver ({'有头可见' if headed else 'headless'}, "
                 f"network={network.describe()}"
                 f"{', profile=' + profile if profile else ''})")
        return SeleniumSession(driver, log)
