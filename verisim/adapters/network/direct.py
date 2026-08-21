"""直连 network adapter —— 第 0 档基线，不走代理、不伪装 TLS。

你的检测器若查 TLS/JA3，会看到本机真实指纹与浏览器声明可能不符 —— 这是基线该暴露的。
"""
from __future__ import annotations

from core.interfaces import NetworkAdapter
from core.persona import Persona


class DirectNetwork(NetworkAdapter):
    name = "direct"

    def endpoint(self) -> str | None:
        return None

    def tls_profile(self, persona: Persona) -> dict:
        return {}  # 基线不伪装

    def describe(self) -> str:
        return "direct (无代理 / 本机 TLS)"
