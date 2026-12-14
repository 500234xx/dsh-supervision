#!/usr/bin/env python3
"""重点工作督办 · 模式 A（全栈一体包）安全热更与容器插件防半新半旧发版脚本（tools/rollout.py）。

完整闭环：
  1. 可选前置执行仓内严格门禁（verify.py fast --strict）与一键打包（pack_all_in_one.py）；
  2. 登录底座平台管理员会话，快照现有 dsh-web-supervision 版本与全部已授权用户 ACL；
  3. 调用 /services/platform/api/admin/catalog/preflight 7 项离线兼容性体检（失败即停）；
  4. 原地上传唯一最新 tools/toolbox/dsh-web-supervision-<ver>.tgz，并校验/兜底恢复授权 ACL 零丢失；
  5. 轮询托管后端 /services/platform/apps/supervision/healthz 确认 200 OK；
  6. 枚举全部在线用户长驻实例并逐一调用 /services/platform/api/admin/instances/<user>/reset-plugins
     优雅刷新插件缓存，彻底消除「后端已新、用户容器仍跑旧前端」的半新半旧状态。

配置方式（严禁硬编码环境地址与口令，全部通过环境变量或参数传入）：
  DSH_ORIGIN       目标底座访问地址（如 https://your-host.example.com）
  DSH_ADMIN_LOGIN  平台管理员登录账号
  DSH_ADMIN_PASS   平台管理员登录口令
  DSH_VERIFY_TLS   默认 1（内网自签证书测试可显式设为 0）

用法：
  python3 tools/rollout.py --dry-run
  DSH_ORIGIN=https://... DSH_ADMIN_LOGIN=... DSH_ADMIN_PASS=... python3 tools/rollout.py
"""
from __future__ import annotations

import argparse
from html.parser import HTMLParser
import json
import os
import subprocess
import sys
import time
from pathlib import Path
from urllib.parse import quote, urljoin

REPO_ROOT = Path(__file__).resolve().parents[1]
TOOLBOX_DIR = REPO_ROOT / "tools" / "toolbox"


def _find_sole_tgz() -> Path:
    cands = sorted(TOOLBOX_DIR.glob("dsh-web-supervision-*.tgz"))
    if len(cands) != 1:
        raise SystemExit(
            f"[rollout] tools/toolbox/ 必须且仅保留唯一最新 dsh-web-supervision-*.tgz（当前: {[p.name for p in cands]}）"
        )
    return cands[0]


def _run_step(cmd: list[str], label: str) -> None:
    print(f"[rollout] ==> {label}: {' '.join(cmd)}", flush=True)
    proc = subprocess.run(cmd, cwd=str(REPO_ROOT), check=False)
    if proc.returncode != 0:
        raise SystemExit(f"[rollout] {label} 失败（exit {proc.returncode}），已中止发版")


class _HiddenInputParser(HTMLParser):
    def __init__(self) -> None:
        super().__init__()
        self.hidden: dict[str, str] = {}

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if tag.lower() != "input":
            return
        attr_map = {str(k).lower(): (v or "") for k, v in attrs}
        if attr_map.get("type", "").lower() == "hidden" and attr_map.get("name"):
            self.hidden[attr_map["name"]] = attr_map.get("value", "")


def _extract_hidden_inputs(html_text: str) -> dict[str, str]:
    parser = _HiddenInputParser()
    parser.feed(html_text or "")
    return parser.hidden


def _login_admin(origin: str, username: str, password: str, *, verify_tls: bool):
    try:
        import requests
        import urllib3
    except ImportError as exc:
        raise SystemExit(f"[rollout] 缺少 requests 依赖: {exc}") from exc

    if not verify_tls:
        urllib3.disable_warnings(urllib3.exceptions.InsecureRequestWarning)

    s = requests.Session()
    s.trust_env = True
    s.verify = verify_tls
    r = s.get(f"{origin}/hub/login", timeout=30)
    hidden = _extract_hidden_inputs(r.text)
    if "isc_sso/oauth2.0/authorize" in r.url or "isc_sso/login" in r.url:
        r_post = s.post(
            r.url,
            data={"login_name": username, "username": username, "password": password, **hidden},
            timeout=30,
            allow_redirects=False,
        )
        cb = r_post.headers.get("Location") or r_post.headers.get("location") or ""
        if not cb:
            raise RuntimeError(f"ISC 登录被拒绝（HTTP {r_post.status_code}）")
        if cb.startswith("/"):
            cb = urljoin(r.url, cb)
        if "#" in cb and "ticket=" in cb:
            frag = cb.split("#", 1)[1]
            cb = f"{cb.split('#', 1)[0]}?{frag}"
        r_cb = s.get(cb, timeout=30, allow_redirects=False)
        if r_cb.status_code not in (200, 302, 303):
            raise RuntimeError(f"Hub 回调失败（HTTP {r_cb.status_code}）")
    else:
        r_post = s.post(
            r.url,
            data={"username": username, "password": password, **hidden},
            headers={"Origin": origin, "Referer": r.url},
            timeout=30,
            allow_redirects=False,
        )
        if r_post.status_code not in (200, 302, 303):
            raise RuntimeError(f"Hub 登录失败（HTTP {r_post.status_code}）")
    r_plat = s.get(f"{origin}/services/platform/oauth_login", timeout=30, allow_redirects=True)
    if r_plat.status_code != 200:
        raise RuntimeError(f"平台 OAuth 会话建立失败（HTTP {r_plat.status_code}）")
    s.headers.update({"Origin": origin, "Referer": f"{origin}/services/platform/ops"})
    rw = s.get(f"{origin}/services/platform/api/whoami", timeout=20)
    if rw.status_code != 200:
        raise RuntimeError(f"管理员身份校验失败（/api/whoami HTTP {rw.status_code}），请核对账号与口令")
    try:
        who = rw.json()
    except Exception as exc:
        raise RuntimeError(f"/api/whoami 返回非 JSON（疑似未通过登录校验）: {exc}") from exc
    if not (who.get("is_admin") or who.get("admin") or who.get("is_platform_admin")):
        raise RuntimeError(f"当前登录账号「{who.get('username') or username}」非平台管理员，无权执行热更发版")
    return s


def _extract_catalog_items(payload) -> list[dict]:
    if isinstance(payload, list):
        return payload
    if isinstance(payload, dict):
        return payload.get("items") or payload.get("packages") or []
    return []


def _find_catalog_entry(payload, pkg_name: str = "dsh-web-supervision") -> dict | None:
    for entry in _extract_catalog_items(payload):
        if not isinstance(entry, dict):
            continue
        ident = entry.get("item") or entry.get("name") or entry.get("package_name")
        if ident == pkg_name:
            return entry
    return None


def _extract_running_instances(payload) -> list[str]:
    if isinstance(payload, dict):
        rows = payload.get("instances")
        if rows is None:
            rows = payload.get("items") or []
    elif isinstance(payload, list):
        rows = payload
    else:
        rows = []
    out: list[str] = []
    for row in rows:
        if not isinstance(row, dict):
            continue
        un = str(row.get("username") or "").strip()
        if un and row.get("running") is True:
            out.append(un)
    return sorted(set(out))


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="dsh-supervision 模式 A 一键安全热更与用户实例插件刷新")
    parser.add_argument("--origin", default=os.environ.get("DSH_ORIGIN", ""), help="目标底座 URL（默认读 DSH_ORIGIN）")
    parser.add_argument("--admin-user", default=os.environ.get("DSH_ADMIN_LOGIN", ""), help="平台管理员账号（默认读 DSH_ADMIN_LOGIN）")
    parser.add_argument("--skip-pack", action="store_true", help="跳过重新打包，直接使用 tools/toolbox/ 唯一现有 .tgz")
    parser.add_argument("--skip-gate", action="store_true", help="跳过前置 verify.py fast --strict 检查")
    parser.add_argument("--extra-users", default="", help="额外强制刷新插件的测试/关键账号（逗号分隔）")
    parser.add_argument("--health-timeout", type=int, default=60, help="等待托管服务 /healthz 就绪超时秒数（默认 60）")
    parser.add_argument("--dry-run", action="store_true", help="仅执行打包与门禁检查，不连接目标环境")
    args = parser.parse_args(argv)

    if not args.skip_pack:
        _run_step([sys.executable, str(REPO_ROOT / "tools" / "pack_all_in_one.py")], "构建全栈一体包")
    if not args.skip_gate:
        _run_step([sys.executable, str(REPO_ROOT / "tools" / "verify.py"), "fast", "--strict"], "仓内严格门禁")

    tgz_path = _find_sole_tgz()
    print(f"[rollout] 目标产物就绪: {tgz_path.name} ({tgz_path.stat().st_size / (1024 * 1024):.2f} MB)")
    if args.dry_run:
        print("[rollout] --dry-run 完成（未执行远端上传与实例刷新）")
        return 0

    origin = str(args.origin or "").strip().rstrip("/")
    admin_user = str(args.admin_user or "").strip()
    admin_pass = os.environ.get("DSH_ADMIN_PASS") or ""
    if not origin or not admin_user or not admin_pass:
        raise SystemExit(
            "[rollout] 缺少远端部署凭据：请提供 --origin / DSH_ORIGIN、--admin-user / DSH_ADMIN_LOGIN 与环境变量 DSH_ADMIN_PASS"
        )

    verify_tls = str(os.environ.get("DSH_VERIFY_TLS", "1")).strip().lower() not in {"0", "false", "no"}
    sa = _login_admin(origin, admin_user, admin_pass, verify_tls=verify_tls)
    print(f"[rollout] 管理员登录成功: {admin_user} @ {origin}")

    # 1. 快照现有 ACL
    rc = sa.get(f"{origin}/services/platform/api/admin/catalog", timeout=30)
    if rc.status_code != 200:
        raise SystemExit(f"[rollout] 查询目录失败: HTTP {rc.status_code}")
    cur = _find_catalog_entry(rc.json())
    old_ver = (cur or {}).get("version") or "<new>"
    vis_mode = (cur or {}).get("visibility_mode") or "assigned"
    usernames = list((cur or {}).get("usernames") or (cur or {}).get("assigned_usernames") or [])
    default_enabled = (cur or {}).get("default_enabled", True)
    print(f"[rollout] ACL 快照: current={old_ver}, visibility_mode={vis_mode}, authorized_users={len(usernames)}")

    # 2. 7 项离线兼容性体检
    raw_bytes = tgz_path.read_bytes()
    rp = sa.post(
        f"{origin}/services/platform/api/admin/catalog/preflight",
        files={"file": (tgz_path.name, raw_bytes, "application/gzip")},
        timeout=60,
    )
    if rp.status_code != 200:
        raise SystemExit(f"[rollout] preflight 失败: HTTP {rp.status_code} {rp.text[:300]}")
    pf = rp.json()
    if not (pf.get("ok") is True or pf.get("passed") is True):
        raise SystemExit(f"[rollout] preflight 未通过: {json.dumps(pf, ensure_ascii=False)}")
    print(f"[rollout] preflight 通过 ({len(pf.get('checks') or [])} checks)")

    # 3. 原地上传并守护 ACL
    ru = sa.post(
        f"{origin}/services/platform/api/admin/catalog",
        data=raw_bytes,
        headers={"Content-Type": "application/gzip"},
        timeout=240,
    )
    if ru.status_code != 200:
        raise SystemExit(f"[rollout] 上传一体包失败: HTTP {ru.status_code} {ru.text[:300]}")
    print(f"[rollout] 上传成功: {ru.text[:180]}")

    if usernames:
        rc2 = sa.get(f"{origin}/services/platform/api/admin/catalog", timeout=30)
        if rc2.status_code != 200:
            raise SystemExit(f"[rollout] 上传后复核目录 ACL 失败: HTTP {rc2.status_code}")
        cur2 = _find_catalog_entry(rc2.json())
        now_users = list((cur2 or {}).get("usernames") or (cur2 or {}).get("assigned_usernames") or [])
        if len(now_users) < len(usernames):
            ra = sa.patch(
                f"{origin}/services/platform/api/admin/catalog/dsh-web-supervision",
                json={"visibility_mode": vis_mode, "usernames": usernames, "default_enabled": default_enabled},
                timeout=30,
            )
            if ra.status_code != 200:
                raise SystemExit(f"[rollout] ACL 恢复失败: HTTP {ra.status_code}")
            print(f"[rollout] 已自动恢复授权成员 ACL ({len(usernames)} 人)")
        else:
            print(f"[rollout] 授权成员 ACL 完整无损 ({len(now_users)} 人)")

    # 4. 等待托管后端 /healthz 就绪
    deadline = time.monotonic() + max(10, args.health_timeout)
    while time.monotonic() < deadline:
        rh = sa.get(f"{origin}/services/platform/apps/supervision/healthz", timeout=15)
        if rh.status_code == 200:
            print(f"[rollout] /healthz 200 OK: {rh.text[:160]}")
            break
        time.sleep(1.5)
    else:
        raise SystemExit("[rollout] 等待托管后端 /healthz 超时")

    # 5. 优雅刷新全部在线运行中的用户实例插件（严格过滤 running=True，防误冷启全站离线容器）
    ri = sa.get(f"{origin}/services/platform/api/admin/instances", timeout=30)
    if ri.status_code != 200:
        raise SystemExit(f"[rollout] 查询在线用户实例列表失败: HTTP {ri.status_code} {ri.text[:200]}")
    running = _extract_running_instances(ri.json())
    extras = [u.strip() for u in args.extra_users.split(",") if u.strip()]
    targets = sorted(set(running) | set(extras))
    refreshed: list[str] = []
    failed: list[str] = []
    for u in targets:
        rr = sa.post(
            f"{origin}/services/platform/api/admin/instances/{quote(u, safe='')}/reset-plugins",
            timeout=30,
        )
        if rr.status_code in (200, 204):
            refreshed.append(u)
        else:
            failed.append(f"{u}(HTTP {rr.status_code})")
    print(f"[rollout] 在线实例插件刷新: {len(refreshed)}/{len(targets)} 成功")
    if failed:
        print(f"[rollout] 刷新异常实例: {', '.join(failed)}")
        return 1
    print(f"[rollout] DONE: {tgz_path.name} 已完成安全热更与全量在线实例刷新")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
