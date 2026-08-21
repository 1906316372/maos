"""静态 Persona provider —— 从 personas/<name>.json 加载一份预写好的身份。

对照未来的 browserforge provider（生成自洽指纹），这个只做加载。
"""
from __future__ import annotations

from pathlib import Path
from typing import Any

from core.interfaces import PersonaProvider
from core.persona import Persona


class StaticPersona(PersonaProvider):
    name = "static"

    def generate(self, spec: dict[str, Any]) -> Persona:
        personas_dir = Path(spec["personas_dir"])
        persona_name = spec["persona_name"]
        path = personas_dir / f"{persona_name}.json"
        if not path.exists():
            raise FileNotFoundError(f"找不到 persona 文件: {path}")
        persona = Persona.load(path)

        # 站点约束仅做提示，不改写身份（静态 provider 的边界）
        want = (spec.get("constraints") or {}).get("device")
        if want == "desktop" and persona.is_mobile:
            print(f"  ! 站点期望 desktop，但 persona {persona.name} 是移动端")
        if want == "mobile" and not persona.is_mobile:
            print(f"  ! 站点期望 mobile，但 persona {persona.name} 是桌面端")
        return persona
