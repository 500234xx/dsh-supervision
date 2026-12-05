#!/bin/sh
# 场景表结构由本服务 alembic 独立管理（sup_alembic_version，与底座平台表互不干扰）
set -e

if [ -n "${DATABASE_URL:-}" ]; then
    export DATABASE_URL="${DATABASE_URL}"
elif [ -n "${DSH_APP_DB_URL:-}" ]; then
    export DATABASE_URL="${DSH_APP_DB_URL}"
else
    : "${DSH_PLATFORM_DB_DSN:?DSH_PLATFORM_DB_DSN 未配置}"
    : "${DSH_PLATFORM_DB_PASSWORD:?DSH_PLATFORM_DB_PASSWORD 未配置}"
    export DATABASE_URL="$(python3 - <<'PY'
import os, urllib.parse
dsn = os.environ["DSH_PLATFORM_DB_DSN"]
pw = urllib.parse.quote(os.environ["DSH_PLATFORM_DB_PASSWORD"], safe="")
print(dsn.replace("platform@", f"platform:{pw}@", 1))
PY
)"
fi

alembic upgrade head

exec uvicorn app.main:app --host 0.0.0.0 --port 8000 --timeout-keep-alive 75
