#!/usr/bin/env python3
"""Verisim —— 拟真测试台入口。

三条正交轴自由组合：
  python run.py --stack fullstack --persona mobile-ios-safari --site my-site-a

零依赖自检（不装任何东西即可跑）：
  python run.py --stack stub --persona desktop-win-chrome --site example
"""
from __future__ import annotations

import argparse
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))  # 让 core / adapters / scenarios 可导入

# Windows 控制台默认 GBK，统一切到 UTF-8 以正常输出符号与中文
for _stream in (sys.stdout, sys.stderr):
    try:
        _stream.reconfigure(encoding="utf-8")  # type: ignore[attr-defined]
    except Exception:
        pass

from core import registry              # noqa: E402
from core.runner import Runner         # noqa: E402


def _list() -> None:
    print("可用 adapter：")
    for kind in registry.all_kinds():
        print(f"  {kind:<9}: {', '.join(registry.available(kind))}")
    print("\n可用 persona：")
    for p in sorted((ROOT / "personas").glob("*.json")):
        print(f"  {p.stem}")
    print("\n可用 stack：")
    for s in sorted((ROOT / "stacks").glob("*.yaml")):
        print(f"  {s.stem}")
    print("\n可用 site：")
    for s in sorted((ROOT / "sites").glob("*.yaml")):
        print(f"  {s.stem}")


def main() -> None:
    ap = argparse.ArgumentParser(description="Verisim 拟真测试台")
    ap.add_argument("--stack", help="stacks/<name>.yaml —— 用哪些工具（轴 A）")
    ap.add_argument("--persona", help="personas/<name>.json —— 模拟谁（轴 B）")
    ap.add_argument("--site", help="sites/<name>.yaml —— 测哪个站（轴 C）")
    ap.add_argument("--force", action="store_true", help="即使 persona 有硬矛盾也运行")
    ap.add_argument("--profile", metavar="NAME",
                    help="持久 profile 名（登录态复用，路 B）。cookie 落 profiles/<NAME>/，"
                         "登一次以后正常启动即为登录态。也可写绝对路径。")
    ap.add_argument("--login", action="store_true",
                    help="登录引导模式：有头打开站点，你手动扫码/登录，成功后自动存进 profile。"
                         "必须配 --profile。会话过期时重跑本模式即可刷新。")
    ap.add_argument("--headed", action="store_true", help="有头模式：显示真实浏览器窗口")
    ap.add_argument("--show-cursor", action="store_true",
                    help="注入可视光标覆盖层，把合成鼠标轨迹画成红点+拖尾（--headed 时默认开启）")
    ap.add_argument("--no-cursor", action="store_true",
                    help="即使有头也不注入可视光标")
    ap.add_argument("--hold", type=int, default=0, metavar="N",
                    help="剧本结束后保持窗口停留 N 秒再关闭（配合 --headed 观看）")
    ap.add_argument("--out", help="把 RunLog 写到指定 JSON 文件")
    ap.add_argument("--list", action="store_true", help="列出所有可用 adapter / persona / stack / site")
    args = ap.parse_args()

    if args.list:
        _list()
        return

    missing = [f"--{n}" for n in ("stack", "persona", "site") if not getattr(args, n)]
    if missing:
        ap.error(f"缺少参数: {', '.join(missing)}（或用 --list 查看可选项）")

    if args.login and not args.profile:
        ap.error("--login 必须配 --profile：登录态要有个 profile 目录来落盘复用。")

    # 持久 profile（路 B）：把 --profile 解析成绝对目录并建好，交给各引擎读 VERISIM_PROFILE
    if args.profile:
        prof = Path(args.profile)
        if not prof.is_absolute():
            prof = ROOT / "profiles" / args.profile
        prof.mkdir(parents=True, exist_ok=True)
        os.environ["VERISIM_PROFILE"] = str(prof)

    # 登录引导模式：强制有头（要看得见窗口去扫码），并临时改跑 manual_login 剧本
    scenario_override = None
    if args.login:
        args.headed = True
        scenario_override = "manual_login"

    if args.headed:
        os.environ["VERISIM_HEADED"] = "1"
    # 有头默认显示可视光标（否则合成鼠标看不见）；--no-cursor 可关，--show-cursor 可强开
    # 登录模式下不注入光标：那是真人在操作，别在页面上画红点干扰扫码。
    if (args.headed or args.show_cursor) and not args.no_cursor and not args.login:
        os.environ["VERISIM_CURSOR"] = "1"
    if args.hold:
        os.environ["VERISIM_HOLD"] = str(args.hold)

    Runner(ROOT).run(args.stack, args.persona, args.site, force=args.force, out=args.out,
                     scenario_override=scenario_override)


if __name__ == "__main__":
    main()
