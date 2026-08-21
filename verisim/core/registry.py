"""Adapter 注册表 —— 名字到实现的映射，惰性导入以便可选依赖缺失时不报错。

新增工具 = 在这里加一行 + 写对应 adapter 文件。
"""
from __future__ import annotations

import importlib
from typing import Any

_TABLES: dict[str, dict[str, tuple[str, str]]] = {
    "persona": {
        "static": ("adapters.persona.static", "StaticPersona"),
        "browserforge": ("adapters.persona.browserforge", "BrowserforgePersona"),
    },
    "network": {
        "direct": ("adapters.network.direct", "DirectNetwork"),
        "proxy": ("adapters.network.proxy", "ProxyNetwork"),
    },
    "engine": {
        "stub": ("adapters.engine.stub", "StubEngine"),
        "playwright": ("adapters.engine.playwright", "PlaywrightEngine"),
        "undetected": ("adapters.engine.undetected", "UndetectedChromeEngine"),
        "nodriver": ("adapters.engine.nodriver", "NodriverEngine"),
        "camoufox": ("adapters.engine.camoufox", "CamoufoxEngine"),
    },
    "behavior": {
        "naive": ("adapters.behavior.naive", "NaiveBehavior"),
        "human": ("adapters.behavior.human", "HumanBehavior"),
    },
}


def available(kind: str) -> list[str]:
    return sorted(_TABLES[kind])


def load_class(kind: str, name: str) -> Any:
    table = _TABLES[kind]
    if name not in table:
        raise KeyError(f"未知的 {kind} adapter: '{name}'（可选: {sorted(table)}）")
    module_path, class_name = table[name]
    module = importlib.import_module(module_path)
    return getattr(module, class_name)


def all_kinds() -> list[str]:
    return list(_TABLES)
