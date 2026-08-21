"""Persona —— 唯一真相源。

所有 adapter 只读这份数据、绝不自己造指纹。这是消除工具间自相矛盾的机制。
"""
from __future__ import annotations

import json
from dataclasses import dataclass, field, asdict
from pathlib import Path
from typing import Any


@dataclass
class Screen:
    width: int
    height: int
    dpr: float = 1.0


@dataclass
class WebGL:
    vendor: str
    renderer: str


@dataclass
class Persona:
    """一个人的完整、自洽的身份指纹。"""

    name: str
    os: str                 # windows | macos | linux | ios | android
    os_version: str
    browser: str            # chrome | firefox | safari | edge
    browser_version: str
    ua_string: str
    locale: str             # en-US
    accept_language: str    # en-US,en;q=0.9
    timezone: str           # America/New_York
    screen: Screen
    webgl: WebGL
    fonts: list[str] = field(default_factory=list)
    hardware_concurrency: int = 8
    device_memory: int = 8
    touch: bool = False
    tempo: str = "average"  # fast | average | slow
    # 引擎专属的富数据（如 browserforge 完整指纹），让上游生成器与引擎共用一份，
    # 不分裂真相源。核心字段之外的东西放这里，不参与一致性校验。
    extra: dict[str, Any] = field(default_factory=dict)

    # ---- 序列化 ----
    @classmethod
    def from_dict(cls, d: dict[str, Any]) -> "Persona":
        d = dict(d)
        d["screen"] = Screen(**d["screen"])
        d["webgl"] = WebGL(**d["webgl"])
        known = {f for f in cls.__dataclass_fields__}
        unknown = set(d) - known
        if unknown:
            raise ValueError(f"persona 存在未知字段: {sorted(unknown)}")
        return cls(**d)

    @classmethod
    def load(cls, path: str | Path) -> "Persona":
        path = Path(path)
        data = json.loads(path.read_text(encoding="utf-8"))
        data.setdefault("name", path.stem)
        return cls.from_dict(data)

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)

    # ---- 便捷判断 ----
    @property
    def is_mobile(self) -> bool:
        return self.os in ("ios", "android")
