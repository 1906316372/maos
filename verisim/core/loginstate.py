"""登录态自检 —— 判断当前会话是否仍处于登录态。

三级信号，从最可靠到最将就：
  1) cookie 地基真相：站点声明 auth_cookie（如知乎 z_c0）时，直接看该 cookie 在不在。
     这是服务端认账的凭证本身，比任何页面元素都可靠——DOM 会改类名、会被登录墙
     盖住，cookie 不会骗人。
  2) URL 强信号：站点声明 login_url_marker（如知乎未登录会重定向到 '/signin'）时，
     当前 URL 命中该标记即判为未登录。
  3) DOM 选择器：探一个"仅登录后出现"的元素（login_check，支持候选列表）作兜底。

任一级给出确定结论即返回；全都无从判断时返回 None（不臆断）。
用 page.evaluate 而非 page.locate 做 DOM 探测：locate 每次未命中都会往 RunLog
写一条 MISS，轮询时会刷屏；evaluate 静默返回布尔。
"""
from __future__ import annotations

import json
from typing import Any

from .interfaces import Page


def _candidates(selector: Any) -> list[str]:
    if selector is None:
        return []
    if isinstance(selector, str):
        return [selector]
    if isinstance(selector, (list, tuple)):
        return [s for s in selector if isinstance(s, str)]
    return []


def _has_auth_cookie(page: Page, auth_cookie: str) -> bool | None:
    """auth_cookie 在不在当前 cookie 里。引擎不支持读 cookie（返回 None）时给 None。"""
    try:
        jar = page.cookies()
    except Exception:
        jar = None
    if jar is None:
        return None
    for ck in jar:
        # 各引擎归一后都带 name 字段（dict 或对象）
        name = ck.get("name") if isinstance(ck, dict) else getattr(ck, "name", None)
        if name == auth_cookie:
            return True
    return False


def is_logged_in(page: Page, selector: Any = None, *,
                 auth_cookie: str | None = None,
                 login_url_marker: str | None = None) -> bool | None:
    """True=已登录，False=未登录，None=无法判定。

    调用方据此分流：True 继续拟真；False 提示重新 --login；None 静默略过
    （无判据时不臆断，避免把"探测失败"误报成"已过期"）。
    """
    # 1) cookie 地基真相（最可靠）
    if auth_cookie:
        by_cookie = _has_auth_cookie(page, auth_cookie)
        if by_cookie is not None:
            return by_cookie

    # 2) URL 强信号：重定向到登录页 => 未登录
    if login_url_marker:
        try:
            if login_url_marker in (page.current_url() or ""):
                return False
        except Exception:
            pass

    # 3) DOM 选择器兜底
    cands = _candidates(selector)
    if not cands:
        return None
    probed_ok = False
    for sel in cands:
        expr = f"document.querySelector({json.dumps(sel)}) !== null"
        try:
            hit = bool(page.evaluate(expr))
        except Exception:
            continue
        probed_ok = True
        if hit:
            return True
    return False if probed_ok else None
