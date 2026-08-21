"""RunLog —— 一次运行发出的所有信号，供与你的检测器判定并排比较。"""
from __future__ import annotations

import json
import time
from dataclasses import dataclass, field, asdict
from pathlib import Path
from typing import Any


@dataclass
class Event:
    t: float            # 相对运行开始的秒数
    layer: str          # scenario | behavior | engine | network | validator
    action: str
    detail: str = ""


class RunLog:
    def __init__(self) -> None:
        self._start = time.time()
        self.events: list[Event] = []
        self.meta: dict[str, Any] = {}

    def emit(self, layer: str, action: str, detail: str = "") -> None:
        ev = Event(round(time.time() - self._start, 4), layer, action, detail)
        self.events.append(ev)
        print(f"  [{ev.t:7.3f}s] {layer:<9} {action:<14} {detail}")

    def elapsed(self) -> float:
        return round(time.time() - self._start, 4)

    def to_dict(self) -> dict[str, Any]:
        return {
            "meta": self.meta,
            "duration_s": self.elapsed(),
            "event_count": len(self.events),
            "events": [asdict(e) for e in self.events],
        }

    def dump(self, path: str | Path) -> None:
        Path(path).write_text(
            json.dumps(self.to_dict(), ensure_ascii=False, indent=2),
            encoding="utf-8",
        )

    def summary(self) -> str:
        by_layer: dict[str, int] = {}
        for e in self.events:
            by_layer[e.layer] = by_layer.get(e.layer, 0) + 1
        parts = ", ".join(f"{k}:{v}" for k, v in sorted(by_layer.items()))
        return f"{len(self.events)} events / {self.elapsed()}s ({parts})"
