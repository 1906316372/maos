"""Runner —— 读 stack + persona + site，组装三条正交轴，执行剧本，产出 RunLog。"""
from __future__ import annotations

import importlib
import os
import time
from pathlib import Path
from typing import Any

from . import config, registry, validator
from .interfaces import BehaviorAdapter, EngineAdapter, NetworkAdapter, PersonaProvider, Scenario
from .runlog import RunLog


class Runner:
    def __init__(self, root: str | Path) -> None:
        self.root = Path(root)

    # ---- 路径解析 ----
    def _stack(self, name: str) -> dict[str, Any]:
        return config.load(self.root / "stacks" / f"{name}.yaml")

    def _site(self, name: str) -> dict[str, Any]:
        return config.load(self.root / "sites" / f"{name}.yaml")

    def run(self, stack_name: str, persona_name: str, site_name: str,
            *, force: bool = False, out: str | Path | None = None,
            scenario_override: str | None = None) -> RunLog:
        log = RunLog()
        stack = self._stack(stack_name)
        site = self._site(site_name)
        log.meta = {
            "stack": stack_name, "persona": persona_name, "site": site_name,
            "adapters": stack,
        }

        print(f"\n▶ stack={stack_name}  persona={persona_name}  site={site_name}")
        print(f"  adapters: {stack}\n")

        # --- 轴 B: Persona ---
        provider: PersonaProvider = registry.load_class("persona", stack["persona"])()
        persona = provider.generate({
            "personas_dir": self.root / "personas",
            "persona_name": persona_name,
            "constraints": site.get("persona_constraints") or {},
        })
        log.emit("engine", "persona", f"{persona.name} ({persona.os}/{persona.browser})")

        # --- 一致性校验（启动前）---
        issues = validator.validate(persona)
        if issues:
            print("一致性校验：")
            for iss in issues:
                print(iss)
                log.emit("validator", iss.level, f"[{iss.code}] {iss.message}")
        else:
            print("一致性校验：✓ persona 自洽，无矛盾")
        if validator.has_errors(issues) and not force:
            raise SystemExit(
                "\n✗ persona 存在硬矛盾（error）。修正后重试，或加 --force 强行运行。")

        # --- 轴 A: Network / Engine / Behavior ---
        network: NetworkAdapter = registry.load_class("network", stack["network"])()
        log.emit("network", "ready", network.describe())

        engine: EngineAdapter = registry.load_class("engine", stack["engine"])()
        behavior: BehaviorAdapter = registry.load_class("behavior", stack["behavior"])(persona)

        # --- 轴 C: Scenario ---（scenario_override 供 --login 等临时改用别的剧本）
        scenario = self._load_scenario(scenario_override or site["scenario"])

        print("\n运行剧本：")
        with engine.launch(persona, network, log) as session:
            page = session.page()
            try:
                scenario.run(page, behavior, site, log)
            except Exception as e:
                # 剧本内部异常不应吞掉后续收尾与落盘：记进 RunLog，让 with 正常
                # 关闭浏览器，出块后照常打印小结、按需写 JSON。（引擎启动失败之类
                # 的异常不在此捕获，仍原样抛出，避免打印误导性的"完成"。）
                import traceback
                log.emit("scenario", "error",
                         f"剧本异常中断：{type(e).__name__}: {e}")
                print("\n✗ 剧本执行异常（已记录，继续收尾）：")
                traceback.print_exc()
            else:
                hold = int(os.environ.get("VERISIM_HOLD", "0") or "0")
                if hold > 0:
                    print(f"\n⏸ 停留 {hold}s，浏览器窗口保持在当前界面（结束后自动关闭）…")
                    log.emit("scenario", "hold", f"{hold}s")
                    time.sleep(hold)

        print(f"\n✓ 完成 — {log.summary()}")
        if out:
            log.dump(out)
            print(f"  RunLog 已写入 {out}")
        return log

    @staticmethod
    def _load_scenario(name: str) -> Scenario:
        module = importlib.import_module(f"scenarios.{name}")
        # 约定：每个剧本模块导出一个名为 SCENARIO 的实例
        return getattr(module, "SCENARIO")
