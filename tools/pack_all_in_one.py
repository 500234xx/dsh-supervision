#!/usr/bin/env python3
"""构建智能督察督办 2.0.0 全栈一体包（All-in-One Native DSH Bundle）：
1. 编译前端插件 `plugin/dsh-web-supervision` 生成 `lib/client.js`；
2. 将前端插件产物（`package.json`、`cordis.patch.yml`、`host.js`、`lib/`、`locale/`）与后端服务（`service/`）
   按平台底座 V3 标准 `package/` 布局打包为 `tools/toolbox/dsh-web-supervision-<version>.tgz`；
3. 自动为一体包内 `package/service/Dockerfile` 生成基于 `FROM dsh-web-platform:local` 的 100% 纯离线构建声明，
   并清理 `tools/toolbox/` 下的历史旧版 `.tgz`。
"""

from __future__ import annotations

import io
import json
import shutil
import subprocess
import tarfile
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
PLUGIN_DIR = REPO_ROOT / "plugin" / "dsh-web-supervision"
SERVICE_DIR = REPO_ROOT / "service"
OUT_DIR = REPO_ROOT / "tools" / "toolbox"

OFFLINE_SERVICE_DOCKERFILE = """# DSH V3 Managed All-in-One Service Image (100% Air-Gapped Offline)
FROM dsh-web-platform:local

WORKDIR /app
RUN rm -rf /app/*
COPY . /app
RUN chmod +x /app/start.sh

EXPOSE 8000
ENTRYPOINT ["/app/start.sh"]
"""

SKIP_PARTS = {"__pycache__", ".pytest_cache", ".ruff_cache", ".DS_Store", "node_modules"}


def _should_skip(path: Path) -> bool:
    return any(part in SKIP_PARTS or part.endswith(".pyc") for part in path.parts)


def _add_bytes(tf: tarfile.TarFile, arcname: str, data: bytes, mode: int = 0o644) -> None:
    info = tarfile.TarInfo(name=arcname)
    info.size = len(data)
    info.mode = mode
    info.mtime = 1733270400
    info.uid = 0
    info.gid = 0
    info.uname = "root"
    info.gname = "root"
    tf.addfile(info, io.BytesIO(data))


def _add_file(tf: tarfile.TarFile, src: Path, arcname: str) -> None:
    raw = src.read_bytes()
    mode = 0o755 if src.suffix == ".sh" else 0o644
    _add_bytes(tf, arcname, raw, mode=mode)


def build_all_in_one(*, skip_build: bool = False) -> Path:
    if not skip_build:
        npm_bin = shutil.which("npm")
        if not npm_bin:
            raise SystemExit("未找到 npm，无法构建前端插件 bundle")
        subprocess.run([npm_bin, "run", "build"], cwd=str(PLUGIN_DIR), check=True)
    elif not (PLUGIN_DIR / "lib" / "client.js").is_file():
        raise SystemExit("缺少已构建的 plugin/dsh-web-supervision/lib/client.js")

    pkg_meta = json.loads((PLUGIN_DIR / "package.json").read_text(encoding="utf-8"))
    version = pkg_meta["version"]
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    out_tgz = OUT_DIR / f"dsh-web-supervision-{version}.tgz"

    for old_tgz in OUT_DIR.glob("dsh-web-supervision-*.tgz"):
        if old_tgz != out_tgz:
            old_tgz.unlink()

    with tarfile.open(out_tgz, "w:gz") as tf:
        for top_file in ("package.json", "cordis.patch.yml", "host.js"):
            _add_file(tf, PLUGIN_DIR / top_file, f"package/{top_file}")

        for sub_dir in ("lib", "locale"):
            base = PLUGIN_DIR / sub_dir
            for item in sorted(base.rglob("*")):
                if item.is_file() and not _should_skip(item):
                    rel = item.relative_to(PLUGIN_DIR).as_posix()
                    _add_file(tf, item, f"package/{rel}")

        _add_bytes(
            tf,
            "package/service/Dockerfile",
            OFFLINE_SERVICE_DOCKERFILE.encode("utf-8"),
            mode=0o644,
        )
        for svc_top in ("start.sh", "alembic.ini", "requirements.txt"):
            _add_file(tf, SERVICE_DIR / svc_top, f"package/service/{svc_top}")

        for svc_sub in ("alembic", "app"):
            base = SERVICE_DIR / svc_sub
            for item in sorted(base.rglob("*")):
                if item.is_file() and not _should_skip(item):
                    rel = item.relative_to(SERVICE_DIR).as_posix()
                    _add_file(tf, item, f"package/service/{rel}")

    size_mb = out_tgz.stat().st_size / (1024 * 1024)
    print(f"Packed All-in-One bundle: {out_tgz.relative_to(REPO_ROOT)} ({size_mb:.2f} MB)")
    return out_tgz


if __name__ == "__main__":
    import argparse

    ap = argparse.ArgumentParser(description="构建重点工作督办 2.5.0 全栈一体包")
    ap.add_argument("--skip-build", action="store_true", help="直接使用已入库的 lib/client.js 打包（供独立单仓 CI 使用）")
    ns = ap.parse_args()
    build_all_in_one(skip_build=ns.skip_build)
