#!/bin/sh
# 场景表结构场景自管（sup_* 由本服务 alembic 负责，独立版本表
# sup_alembic_version，与底座的平台表互不干扰）：
# - 全新库：跑全量迁移
# - 本链管理的库（版本表在）：正常 upgrade——中间版本（如
#   0017→0018）必须跑数据迁移，不能 stamp 跳过
# - 底座历史部署（sup_* 由旧链建好、版本表不在）：stamp 收编后 no-op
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

if python3 - <<'PY'
import os, sys
from sqlalchemy import create_engine, text
db_url = os.environ["DATABASE_URL"]
if not db_url.startswith("postgresql"):
    sys.exit(1)
e = create_engine(db_url)
with e.connect() as c:
    cats = c.execute(text("SELECT to_regclass('sup_categories')")).scalar()
    ver = c.execute(text("SELECT to_regclass('sup_alembic_version')")).scalar()
# 表在而版本表不在 = 底座旧链库，先 stamp 到拆库基线 0017 再正常 upgrade，
# 绝不 stamp head 跳过 0018/0019/0020
sys.exit(0 if (cats and not ver) else 1)
PY
then
    alembic stamp 0017
fi
alembic upgrade head

exec uvicorn app.main:app --host 0.0.0.0 --port 8000 --timeout-keep-alive 75
