"""Human 行为 —— 拟人运动模型（补行为轴 ③）。

自包含实现 ghost-cursor / HumanCursor 同类技术，只通过 Page 低级原语工作，
因此可套在任意引擎（playwright / undetected / nodriver / camoufox）上：

  · 鼠标：三次贝塞尔曲线路径 + 随机控制点弯曲 + 概率性过冲回正
  · 命中：落在元素内偏离正中心的一点（人类不点正中心）
  · 节奏：步长/停顿受 persona.tempo 调制，含 Fitts 律时长
  · 打字：每键高斯延迟 + 词间"思考"停顿
  · 停留：高斯分布而非固定 sleep

要换成真实库（如 Selenium 版 HumanCursor），在本层替换即可，上下游不动。
"""
from __future__ import annotations

import math
import random
import time

from core.interfaces import BehaviorAdapter, Page
from core.runlog import RunLog

_TEMPO = {"fast": 0.6, "average": 1.0, "slow": 1.55}


class HumanBehavior(BehaviorAdapter):
    name = "human"

    def __init__(self, persona) -> None:
        super().__init__(persona)
        self._scale = _TEMPO.get(persona.tempo, 1.0)
        w, h = persona.screen.width, persona.screen.height
        # 起始鼠标位置：视口内的一个随机点，而非 (0,0)
        self._pos = (random.uniform(0.3, 0.7) * w, random.uniform(0.3, 0.7) * h)

    # ---------------------------------------------------------------- 鼠标
    def _bezier(self, x0, y0, x1, y1):
        dist = math.hypot(x1 - x0, y1 - y0)
        # 控制点：在连线中段向垂直方向随机偏移，制造自然弧线。
        # 弯度收敛并封顶（±55px）——远距离也不甩出去，保持"直奔目标"。
        mx, my = (x0 + x1) / 2, (y0 + y1) / 2
        nx, ny = -(y1 - y0), (x1 - x0)
        norm = math.hypot(nx, ny) or 1.0
        bend = random.uniform(-0.12, 0.12) * dist
        bend = max(-55.0, min(55.0, bend))
        c1 = (x0 + (mx - x0) * 0.5 + nx / norm * bend * 0.6,
              y0 + (my - y0) * 0.5 + ny / norm * bend * 0.6)
        c2 = (mx + (x1 - mx) * 0.5 + nx / norm * bend,
              my + (y1 - my) * 0.5 + ny / norm * bend)
        steps = max(10, min(64, int(dist / 7)))
        pts = []
        for i in range(1, steps + 1):
            t = i / steps
            u = 1 - t
            x = (u**3 * x0 + 3 * u**2 * t * c1[0] + 3 * u * t**2 * c2[0] + t**3 * x1)
            y = (u**3 * y0 + 3 * u**2 * t * c1[1] + 3 * u * t**2 * c2[1] + t**3 * y1)
            pts.append((x, y))
        return pts, dist

    def _move_to(self, page: Page, tx: float, ty: float, speed: float = 1.0) -> None:
        x0, y0 = self._pos
        pts, dist = self._bezier(x0, y0, tx, ty)
        # Fitts 律估算总时长（秒），按 tempo 与 speed 缩放（speed<1 更快，末端微调用）
        total = (0.08 + 0.11 * math.log2(dist / 40 + 1)) * self._scale * speed
        per = total / max(1, len(pts))
        for (x, y) in pts:
            jx, jy = random.gauss(0, 0.6), random.gauss(0, 0.6)  # 手部微抖
            page.mouse_move(x + jx, y + jy)
            time.sleep(max(0.0, per * random.uniform(0.6, 1.4)))
        self._pos = (tx, ty)

    def _approach(self, page: Page, tx: float, ty: float) -> None:
        """一次直奔目标：主运动带弹道偏差（有时冲过头、有时差一点没到），
        偏差可感时再补一个又快又短的微修正落到真点。取代旧的"两段独立过冲"。"""
        x0, y0 = self._pos
        dist = math.hypot(tx - x0, ty - y0) or 1.0
        ux, uy = (tx - x0) / dist, (ty - y0) / dist   # 接近方向单位向量
        # 弹道偏差：高斯，均值 0 —— 正=冲过头，负=差一点，正是"多一点/少一点"
        over = max(-22.0, min(22.0, random.gauss(0.0, 9.0)))
        ax, ay = tx + ux * over, ty + uy * over
        self._move_to(page, ax, ay)                   # 主运动，直奔
        if math.hypot(ax - tx, ay - ty) > 5.0:        # 偏差可感 -> 快速微修正
            time.sleep(random.uniform(0.02, 0.06) * self._scale)
            self._move_to(page, tx, ty, speed=0.45)

    def click(self, page: Page, selector: str, log: RunLog) -> bool:
        box = page.locate(selector)
        if box is None:
            log.emit("behavior", "click", f"{selector} (未命中，跳过)")
            return False
        cx, cy = box.center()
        # 命中点：中心附近的高斯偏移，限制在内 70% 区域
        tx = cx + random.gauss(0, box.width * 0.18)
        ty = cy + random.gauss(0, box.height * 0.18)
        tx = min(box.x + box.width * 0.85, max(box.x + box.width * 0.15, tx))
        ty = min(box.y + box.height * 0.85, max(box.y + box.height * 0.15, ty))

        self._approach(page, tx, ty)                  # 一次直奔 + 末端微调
        time.sleep(random.uniform(0.03, 0.12) * self._scale)  # 按下前的短暂定位
        page.mouse_down()
        time.sleep(random.uniform(0.04, 0.11))                # 按下停留
        page.mouse_up()
        log.emit("behavior", "click", f"{selector} @({tx:.0f},{ty:.0f}) 直奔+微调")
        return True

    def hover(self, page: Page, selector: str, log: RunLog) -> bool:
        """拟人轨迹移到元素上但不点击（留下红点轨迹，配合 goto 可靠打开 SPA 链接）。"""
        box = page.locate(selector)
        if box is None:
            log.emit("behavior", "hover", f"{selector} (未命中，跳过)")
            return False
        cx, cy = box.center()
        tx = cx + random.gauss(0, box.width * 0.18)
        ty = cy + random.gauss(0, box.height * 0.18)
        tx = min(box.x + box.width * 0.85, max(box.x + box.width * 0.15, tx))
        ty = min(box.y + box.height * 0.85, max(box.y + box.height * 0.15, ty))
        self._approach(page, tx, ty)
        log.emit("behavior", "hover", f"{selector} @({tx:.0f},{ty:.0f}) 拟人移动")
        return True

    # ---------------------------------------------------------------- 键盘
    def type_text(self, page: Page, text: str, log: RunLog) -> None:
        for ch in text:
            page.key_press(ch)
            delay = random.gauss(0.12, 0.045) * self._scale
            if ch == " ":
                delay += random.uniform(0.0, 0.14)            # 词间略长
            if random.random() < 0.06:
                delay += random.uniform(0.15, 0.5)            # 偶发"思考"停顿
            time.sleep(max(0.02, delay))
        log.emit("behavior", "type", f"{len(text)} chars 变节奏")

    def press_enter(self, page: Page, log: RunLog) -> None:
        # 打完字到敲回车之间有个自然的短停顿（像人确认了一下再回车）
        time.sleep(random.uniform(0.12, 0.45) * self._scale)
        page.press_key("Enter")
        log.emit("behavior", "enter", "回车提交")

    def clear_field(self, page: Page, log: RunLog, count: int = 12) -> None:
        # 真人清空旧词：连按退格（有时略停顿），而非编程式一次性置空
        for _ in range(count):
            page.press_key("Backspace")
            time.sleep(random.uniform(0.03, 0.09) * self._scale)
        log.emit("behavior", "clear", f"退格 {count} 次清空输入框")

    # ---------------------------------------------------------------- 滚动
    def scroll(self, page: Page, amount: int, log: RunLog) -> None:
        remaining = amount
        steps = random.randint(3, 6)
        for _ in range(steps):
            chunk = int(amount / steps * random.uniform(0.6, 1.4))
            chunk = max(-remaining, min(remaining, chunk)) if amount >= 0 else chunk
            page.scroll_by(0, chunk)
            remaining -= chunk
            time.sleep(random.uniform(0.05, 0.22) * self._scale)
        if remaining:
            page.scroll_by(0, remaining)
        log.emit("behavior", "scroll", f"dy={amount} 分 {steps} 段缓动")

    # ---------------------------------------------------------------- 停留
    def dwell(self, log: RunLog, reason: str = "") -> None:
        base = random.gauss(0.9, 0.35) * self._scale
        t = max(0.15, base)
        time.sleep(t)
        log.emit("behavior", "dwell", f"{reason or '停留'} {t:.2f}s")
