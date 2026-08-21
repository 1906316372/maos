"""一致性校验器 —— 消除工具间自相矛盾。

启动前跑：交叉校验 Persona 内部是否自洽。它列出的"矛盾点清单"，
正是你自己的检测程序该盯的特征 —— 两边可以共用一份规则。

（启动后校验 —— 让浏览器访问探测页确认指纹真的落地 —— 见 probe_live()，
待接入真实 Engine 后启用。）
"""
from __future__ import annotations

from dataclasses import dataclass

from .persona import Persona

ERROR = "error"
WARN = "warn"


@dataclass
class Issue:
    level: str      # error | warn
    code: str
    message: str

    def __str__(self) -> str:
        mark = "✗" if self.level == ERROR else "!"
        return f"  {mark} [{self.code}] {self.message}"


# OS -> 期望出现在 UA 中的标记
_OS_UA_TOKEN = {
    "windows": "Windows NT",
    "macos": "Mac OS X",
    "linux": "Linux",
    "ios": "iPhone OS",
    "android": "Android",
}

# 浏览器 -> UA 中应出现 / 不应出现的标记
_BROWSER_UA = {
    "chrome": (["Chrome/"], ["Firefox/"]),
    "edge": (["Edg/"], ["Firefox/"]),
    "firefox": (["Firefox/"], ["Chrome/"]),
    "safari": (["Safari/", "Version/"], ["Chrome/", "Chromium"]),
}

# OS -> WebGL renderer 中合理的图形栈关键字
_OS_GPU_HINT = {
    "windows": ["ANGLE", "Direct3D", "D3D11"],
    "macos": ["Apple", "Metal"],
    "linux": ["Mesa", "llvmpipe", "SwiftShader"],
    "ios": ["Apple"],
    "android": ["Adreno", "Mali", "PowerVR", "ANGLE"],
}

# 服务器 / 无头环境常见、真人极少的 renderer 关键字
_SERVER_GPU = ["SwiftShader", "llvmpipe", "Mesa OffScreen"]

# locale 语言 -> 合理时区前缀（粗粒度启发式）
_LOCALE_TZ = {
    "en-US": ["America/"],
    "en-GB": ["Europe/London"],
    "zh-CN": ["Asia/Shanghai", "Asia/Urumqi", "Asia/Chongqing"],
    "zh-TW": ["Asia/Taipei"],
    "ja-JP": ["Asia/Tokyo"],
    "de-DE": ["Europe/Berlin"],
    "fr-FR": ["Europe/Paris"],
}


def validate(persona: Persona) -> list[Issue]:
    issues: list[Issue] = []
    ua = persona.ua_string

    # 1) UA 的 OS 是否与声明的 OS 一致
    token = _OS_UA_TOKEN.get(persona.os)
    if token and token not in ua:
        issues.append(Issue(ERROR, "os-ua-mismatch",
                            f"os={persona.os} 但 UA 未包含 '{token}'"))

    # 2) UA 的浏览器标记
    spec = _BROWSER_UA.get(persona.browser)
    if spec:
        want, forbid = spec
        if not any(w in ua for w in want):
            issues.append(Issue(ERROR, "browser-ua-mismatch",
                                f"browser={persona.browser} 但 UA 缺少 {want}"))
        for f in forbid:
            if f in ua:
                issues.append(Issue(ERROR, "browser-ua-contradiction",
                                    f"browser={persona.browser} 的 UA 里不该出现 '{f}'"))

    # 3) WebGL renderer 与 OS 的图形栈是否吻合
    renderer = persona.webgl.renderer
    hints = _OS_GPU_HINT.get(persona.os, [])
    if hints and not any(h in renderer for h in hints):
        issues.append(Issue(WARN, "webgl-os-mismatch",
                            f"os={persona.os} 但 WebGL renderer 不含 {hints}: '{renderer}'"))
    for s in _SERVER_GPU:
        if s in renderer:
            issues.append(Issue(WARN, "webgl-server-gpu",
                                f"renderer 含服务器/无头特征 '{s}'，真人极少出现"))

    # 4) touch 与 OS 类型是否匹配
    if persona.is_mobile and not persona.touch:
        issues.append(Issue(ERROR, "touch-mobile",
                            f"移动端 os={persona.os} 应 touch=true"))
    if not persona.is_mobile and persona.touch:
        issues.append(Issue(WARN, "touch-desktop",
                            f"桌面端 os={persona.os} 通常 touch=false"))

    # 5) 时区与 locale 的合理性
    tzs = _LOCALE_TZ.get(persona.locale)
    if tzs and not any(persona.timezone.startswith(t) or persona.timezone == t for t in tzs):
        issues.append(Issue(WARN, "tz-locale-mismatch",
                            f"locale={persona.locale} 与 timezone={persona.timezone} 不太吻合（期望 {tzs}）"))

    # 6) accept_language 是否以 locale 开头
    if not persona.accept_language.startswith(persona.locale.split("-")[0]):
        issues.append(Issue(WARN, "accept-language",
                            f"accept_language='{persona.accept_language}' 与 locale={persona.locale} 不一致"))

    # 7) 硬件参数是否落在人类常见区间
    if not (2 <= persona.hardware_concurrency <= 64):
        issues.append(Issue(WARN, "hardware-concurrency",
                            f"hardware_concurrency={persona.hardware_concurrency} 超出常见区间 2..64"))
    if persona.screen.dpr <= 0 or persona.screen.dpr > 4:
        issues.append(Issue(WARN, "dpr-range",
                            f"screen.dpr={persona.screen.dpr} 不合理"))

    return issues


def has_errors(issues: list[Issue]) -> bool:
    return any(i.level == ERROR for i in issues)
