"""browserforge Persona provider —— 第 3 档（轴 B：生成自洽指纹）。

用已有的 personas/<name>.json 作"约束种子"（取其 os / browser / timezone /
locale），交给 browserforge 生成一整套内部自洽的浏览器指纹（UA / 屏幕 /
显卡 / 字体 / 硬件并发…），映射回 Verisim 的 Persona，并把 browserforge
原始 Fingerprint 存进 persona.extra，供 camoufox 引擎直接消费 —— 上游生成
与下游注入共用同一份指纹，不分裂真相源。

需要: pip install browserforge
"""
from __future__ import annotations

from pathlib import Path
from typing import Any

from core.interfaces import PersonaProvider
from core.persona import Persona, Screen, WebGL


def _g(obj: Any, *names, default=None):
    """从对象属性或字典键里取值，容忍 browserforge 版本间的结构差异。"""
    for n in names:
        if isinstance(obj, dict) and n in obj:
            return obj[n]
        if hasattr(obj, n):
            return getattr(obj, n)
    return default


class BrowserforgePersona(PersonaProvider):
    name = "browserforge"

    def generate(self, spec: dict[str, Any]) -> Persona:
        try:
            from browserforge.fingerprints import FingerprintGenerator
        except ModuleNotFoundError as e:
            raise SystemExit(
                "browserforge 未安装。运行：\n  pip install browserforge") from e

        # --- 约束种子：优先读同名 persona 文件，否则从名字里猜 ---
        name = spec["persona_name"]
        seed = {}
        seed_path = Path(spec["personas_dir"]) / f"{name}.json"
        if seed_path.exists():
            import json
            seed = json.loads(seed_path.read_text(encoding="utf-8"))
        os_name = seed.get("os") or self._guess(name, ("windows", "macos", "linux", "ios", "android"), "windows")
        browser = seed.get("browser") or self._guess(name, ("chrome", "firefox", "safari", "edge"), "chrome")

        gen = FingerprintGenerator()
        # browserforge 用 os 名可能是 'macos'；兼容传参
        try:
            fp = gen.generate(browser=browser, os=os_name)
        except Exception:
            fp = gen.generate()  # 退回无约束，仍自洽

        nav = _g(fp, "navigator", default=fp)
        scr = _g(fp, "screen", default=None)
        vc = _g(fp, "videoCard", "video_card", default=None)

        ua = _g(nav, "userAgent", "user_agent", default=seed.get("ua_string", ""))
        language = _g(nav, "language", default=seed.get("locale", "en-US"))
        persona = Persona(
            name=name,
            os=os_name,
            os_version=str(seed.get("os_version", "")),
            browser=browser,
            browser_version=str(seed.get("browser_version", "")),
            ua_string=ua,
            locale=language,
            accept_language=_g(nav, "languages", default=None) and self._accept(_g(nav, "languages"))
                            or seed.get("accept_language", f"{language},en;q=0.9"),
            timezone=seed.get("timezone", "America/New_York"),
            screen=Screen(
                width=int(_g(scr, "width", default=seed.get("screen", {}).get("width", 1920))),
                height=int(_g(scr, "height", default=seed.get("screen", {}).get("height", 1080))),
                dpr=float(_g(scr, "devicePixelRatio", "device_pixel_ratio", default=1.0)),
            ),
            webgl=WebGL(
                vendor=str(_g(vc, "vendor", default="Google Inc.")),
                renderer=str(_g(vc, "renderer", default="ANGLE")),
            ),
            fonts=list(_g(fp, "fonts", default=seed.get("fonts", [])) or []),
            hardware_concurrency=int(_g(nav, "hardwareConcurrency", "hardware_concurrency", default=8)),
            device_memory=int(_g(nav, "deviceMemory", "device_memory", default=8) or 8),
            touch=bool(_g(nav, "maxTouchPoints", "max_touch_points", default=0)) or os_name in ("ios", "android"),
            tempo=seed.get("tempo", "average"),
            extra={"browserforge_fingerprint": fp},   # 供 camoufox 直接注入
        )
        return persona

    @staticmethod
    def _guess(name: str, options, default: str) -> str:
        low = name.lower()
        alias = {"win": "windows", "mac": "macos"}
        for o in options:
            if o in low:
                return o
        for k, v in alias.items():
            if k in low:
                return v
        return default

    @staticmethod
    def _accept(languages) -> str:
        try:
            langs = list(languages)
            parts = [langs[0]]
            for i, l in enumerate(langs[1:], start=1):
                parts.append(f"{l};q={max(0.1, 1 - i * 0.1):.1f}")
            return ",".join(parts)
        except Exception:
            return ""
