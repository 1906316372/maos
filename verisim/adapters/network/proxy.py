"""Proxy network adapter —— 第 3 档（轴 ②）。

从环境变量 VERISIM_PROXY 读代理（如 http://user:pass@host:port 或
socks5://host:port），提供给引擎的 --proxy-server / Camoufox(proxy=...)。
未配置时降级为直连并明确告警，让全栈档在没有真实代理时仍可跑通。

关于 TLS/JA3：本层只改变出口 IP。因为引擎用的是真实浏览器（camoufox=真
Firefox），其 TLS 指纹本就与所声称的浏览器一致，无需额外伪装；纯 HTTP
客户端才需要 curl_cffi / tls-client 那类库来对齐 JA3。
"""
from __future__ import annotations

import os

from core.interfaces import NetworkAdapter
from core.persona import Persona


class ProxyNetwork(NetworkAdapter):
    name = "proxy"

    def __init__(self) -> None:
        self._endpoint = os.environ.get("VERISIM_PROXY") or None
        if not self._endpoint:
            print("  ! 未设置 VERISIM_PROXY，proxy 层降级为直连"
                  "（设置示例：export VERISIM_PROXY=http://user:pass@host:port）")

    def endpoint(self) -> str | None:
        return self._endpoint

    def tls_profile(self, persona: Persona) -> dict:
        return {"transport": "browser-native", "note": "真实浏览器 TLS，随 persona.browser 自洽"}

    def describe(self) -> str:
        if self._endpoint:
            shown = self._endpoint.split("@")[-1]  # 不打印可能含凭据的部分
            return f"proxy ({shown})"
        return "proxy (未配置 → 直连降级)"
