"""通用剧本：浏览 + 登录。

用站点无关的语义动作书写，选择器全部来自 site profile。
同一份剧本跑在任何网站上 —— 换站只需换 sites/*.yaml。
"""
from __future__ import annotations

from typing import Any

from core.interfaces import BehaviorAdapter, Page, Scenario
from core.runlog import RunLog


class BrowseAndLogin(Scenario):
    name = "browse_and_login"

    def run(self, page: Page, behavior: BehaviorAdapter, site: dict[str, Any], log: RunLog) -> None:
        sel = site.get("selectors", {}) or {}
        creds = site.get("credentials", {}) or {}

        # 1) 落地首页
        page.goto(site["base_url"])
        behavior.dwell(log, "首屏观察")

        # 2) 浏览信息流：滚动几屏、随手停留
        for n in range(site.get("scroll_rounds", 3)):
            behavior.scroll(page, 600, log)
            behavior.dwell(log, f"读第 {n + 1} 屏")

        # 3) 若有 feed 元素，"点开"一条
        if "feed" in sel:
            behavior.click(page, sel["feed"], log)
            behavior.dwell(log, "看内容")

        # 4) 登录（选择器缺失时自动跳过，便于对空站点做冒烟）
        if "login_btn" in sel:
            behavior.click(page, sel["login_btn"], log)
            behavior.dwell(log, "等表单")
            if "username" in sel:
                behavior.click(page, sel["username"], log)
                behavior.type_text(page, creds.get("username", "demo_user"), log)
            if "password" in sel:
                behavior.click(page, sel["password"], log)
                behavior.type_text(page, creds.get("password", "demo_pass"), log)
            if "submit" in sel:
                behavior.click(page, sel["submit"], log)
                behavior.dwell(log, "等跳转")

        log.emit("scenario", "done", f"final_url={page.current_url()}")


SCENARIO = BrowseAndLogin()
