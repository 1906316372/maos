"""接口契约 —— 每层一个抽象基类，每个工具是实现它的一块 adapter。

运行器只认这些接口，不认具体工具；换工具 = 换配置里的 adapter 名。

关键边界：Engine 只暴露低级原语（移动到坐标、按下、输入字符），
不提供 humanClick。"像人" 是 Behavior 层的职责，它调用 Engine 原语
来"画"出人类轨迹 —— 这样行为库能套在任意 Engine 上，永不与浏览器耦合。
"""
from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass
from typing import Any

from .persona import Persona
from .runlog import RunLog


@dataclass
class BoundingBox:
    x: float
    y: float
    width: float
    height: float

    def center(self) -> tuple[float, float]:
        return self.x + self.width / 2, self.y + self.height / 2


# ---------------------------------------------------------------- Persona 层
class PersonaProvider(ABC):
    """生成 / 加载一份自洽的 Persona。"""

    name: str = "persona"

    @abstractmethod
    def generate(self, spec: dict[str, Any]) -> Persona:
        ...


# ---------------------------------------------------------------- Network 层
class NetworkAdapter(ABC):
    """出口代理 + TLS 画像，需与 persona.browser 一致。"""

    name: str = "network"

    @abstractmethod
    def endpoint(self) -> str | None:
        """代理地址；None 表示直连。"""

    def tls_profile(self, persona: Persona) -> dict[str, Any]:
        """应向服务端呈现的 TLS/JA3 画像。基线直连返回空。"""
        return {}

    def describe(self) -> str:
        return self.name


# ---------------------------------------------------------------- Engine 层
class Page(ABC):
    """浏览器页面的低级原语。Behavior 层只允许调用这些方法。"""

    @abstractmethod
    def goto(self, url: str) -> None: ...

    @abstractmethod
    def locate(self, selector: str) -> BoundingBox | None:
        """返回元素包围盒；找不到返回 None。"""

    @abstractmethod
    def mouse_move(self, x: float, y: float) -> None: ...

    @abstractmethod
    def mouse_down(self) -> None: ...

    @abstractmethod
    def mouse_up(self) -> None: ...

    @abstractmethod
    def key_press(self, char: str) -> None:
        """输入单个字符（低级；拟人节奏由 Behavior 层负责）。"""

    @abstractmethod
    def press_key(self, name: str) -> None:
        """按下一个命名键（如 Enter / Tab）。与 key_press 不同：它触发按键
        语义（表单提交、换行），而非仅插入字符。拟人计时由 Behavior 层负责。"""

    @abstractmethod
    def scroll_by(self, dx: float, dy: float) -> None: ...

    @abstractmethod
    def evaluate(self, script: str) -> Any:
        """在页面上下文执行 JS，用于探测指纹是否落地。"""

    @abstractmethod
    def back(self) -> None:
        """浏览器历史后退一步（等价于用户点后退键）。用于"看完结果再返回"。"""

    @abstractmethod
    def wait_ready(self, timeout: float = 8.0) -> None:
        """等页面加载稳定后再返回（真人会等内容差不多出来才动下一步）。
        尽力而为：能用 networkidle 就用，否则轮询 document.readyState。"""

    @abstractmethod
    def current_url(self) -> str: ...

    @abstractmethod
    def viewport(self) -> tuple[int, int]: ...

    def cookies(self) -> list[dict[str, Any]] | None:
        """返回当前浏览器 cookie（至少含 name / domain 字段）；引擎不支持时返回 None。
        非抽象：默认不支持（如 stub）。用于"登录态自检"读地基真相（如知乎的 z_c0），
        比 DOM 选择器可靠得多。"""
        return None


class Session(ABC):
    """一个已启动的浏览器会话。"""

    @abstractmethod
    def page(self) -> Page: ...

    @abstractmethod
    def close(self) -> None: ...

    def __enter__(self) -> "Session":
        return self

    def __exit__(self, *exc: Any) -> None:
        self.close()


class EngineAdapter(ABC):
    """驱动浏览器并落地指纹（L1 控制 + L2 反检测合一）。"""

    name: str = "engine"

    @abstractmethod
    def launch(self, persona: Persona, network: NetworkAdapter, log: RunLog) -> Session:
        ...


# ---------------------------------------------------------------- Behavior 层
class BehaviorAdapter(ABC):
    """把 Page 的低级原语包装成拟人动作。读 persona.touch / tempo。"""

    name: str = "behavior"

    def __init__(self, persona: Persona) -> None:
        self.persona = persona

    @abstractmethod
    def click(self, page: Page, selector: str, log: RunLog) -> bool:
        """定位并点击；返回是否命中元素。"""

    def hover(self, page: Page, selector: str, log: RunLog) -> bool:
        """把光标移到元素上但**不点击**；返回是否命中。非抽象：默认瞬移到中心，
        human 覆盖为拟人贝塞尔轨迹。用于"先把鼠标移过去再用 goto 打开"——既留下
        可见轨迹，又避开 SPA 站点点击开新标签导致标签页跟丢的坑。"""
        box = page.locate(selector)
        if box is None:
            log.emit("behavior", "hover", f"{selector} (未命中，跳过)")
            return False
        cx, cy = box.center()
        page.mouse_move(cx, cy)
        log.emit("behavior", "hover", f"{selector} @({cx:.0f},{cy:.0f})")
        return True

    @abstractmethod
    def type_text(self, page: Page, text: str, log: RunLog) -> None:
        """向当前聚焦元素输入文本。"""

    @abstractmethod
    def press_enter(self, page: Page, log: RunLog) -> None:
        """在当前聚焦元素上敲回车（拟人计时）。用于表单/搜索提交。"""

    @abstractmethod
    def clear_field(self, page: Page, log: RunLog, count: int = 12) -> None:
        """清空当前聚焦输入框（连按退格，拟人计时）。二次搜索前删旧词用。"""

    @abstractmethod
    def scroll(self, page: Page, amount: int, log: RunLog) -> None: ...

    @abstractmethod
    def dwell(self, log: RunLog, reason: str = "") -> None:
        """停留 / 思考间隔。"""


# ---------------------------------------------------------------- Scenario 层
class Scenario(ABC):
    """通用语义剧本，写成站点无关的高级动作，跨站复用。"""

    name: str = "scenario"

    @abstractmethod
    def run(self, page: Page, behavior: BehaviorAdapter, site: dict[str, Any], log: RunLog) -> None:
        ...
