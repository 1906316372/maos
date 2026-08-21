"""登录引导剧本（一次性）——配合 `run.py --login --profile <名>` 使用。

不脚本化账号密码（知乎密码登录几乎必触发验证码/风控）。而是：有头打开站点，
把窗口交给真人手动登录（推荐扫码），持久 profile 会自动把 cookie 落盘。剧本这边
只负责轮询"登录态选择器"，一旦检测到登录成功就收尾——所以窗口会一直停留到你登完。

会话过期时，重跑同一条 --login 命令刷新即可（cookie 写回同一个 profile）。
"""
from __future__ import annotations

import time
from typing import Any

from core.interfaces import BehaviorAdapter, Page, Scenario
from core.loginstate import is_logged_in
from core.runlog import RunLog


class ManualLogin(Scenario):
    name = "manual_login"

    def run(self, page: Page, behavior: BehaviorAdapter, site: dict[str, Any], log: RunLog) -> None:
        sel = site.get("selectors", {}) or {}
        check = sel.get("login_check")
        auth_cookie = site.get("auth_cookie")             # 地基真相（如知乎 z_c0）
        url_marker = site.get("login_url_marker")         # 未登录重定向标记（如 /signin）
        timeout = int(site.get("login_wait", 300))        # 给真人扫码/登录的最长等待（秒）
        settle = int(site.get("login_settle", 6))         # 登录后落盘缓冲（秒），见文末说明

        def logged_in() -> bool:
            return is_logged_in(page, check, auth_cookie=auth_cookie,
                                login_url_marker=url_marker) is True

        page.goto(site["base_url"])
        log.emit("scenario", "login", "已打开站点，等待人工登录…")
        print("\n👉 请在弹出的浏览器窗口里手动登录（推荐扫码，最不易触发风控）。")

        if not check and not auth_cookie:
            # 完全没有判据：退化为"固定等一段时间再关窗"。
            print(f"   未配置 login_check/auth_cookie，将等待 {timeout}s 后自动关闭（期间请完成登录）。")
            log.emit("scenario", "login", f"无判据，固定等待 {timeout}s")
            time.sleep(timeout)
            print("✅ 等待结束。若已登录，会话已随 profile 落盘。")
            log.emit("scenario", "done", f"final_url={page.current_url()}")
            return

        print("   登录成功后本程序会自动检测并结束（会话已保存）。")
        interval = 2.0
        waited = 0.0
        while waited < timeout:
            if logged_in():
                # 关键：登录后停留几秒再退。持久 cookie（登录令牌）走惰性提交，
                # 需给 Chrome 一点时间；配合引擎侧的优雅关闭（Browser.close 触发
                # Flush）才能真正落盘到 profile，否则下次启动读盘仍是未登录。
                print(f"\n✅ 检测到登录态，正在落盘会话（停留 {settle}s）…")
                log.emit("scenario", "login", "✓ 登录成功，落盘中")
                time.sleep(settle)
                print("   会话已保存到 profile。以后正常启动即为登录态。")
                log.emit("scenario", "done", f"final_url={page.current_url()}")
                return
            time.sleep(interval)
            waited += interval

        print("\n⚠ 超时未检测到登录态。若你其实已登录，会话仍会随 profile 保存；"
              "否则请重跑 --login 再试。")
        log.emit("scenario", "login", f"⚠ {timeout}s 内未检测到登录态")
        log.emit("scenario", "done", f"final_url={page.current_url()}")


SCENARIO = ManualLogin()
