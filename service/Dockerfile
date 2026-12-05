ARG APP_BASE_IMAGE=dsh-web-platform:local
FROM ${APP_BASE_IMAGE}

ARG PIP_INDEX_URL=""
ARG PIP_TRUSTED_HOST=""

WORKDIR /app
RUN rm -rf /app/*
COPY requirements.txt .
RUN python3 -c "import importlib.util as u; mods=('fastapi','uvicorn','sqlalchemy','alembic','psycopg2','httpx','itsdangerous','apscheduler','openpyxl','docx'); missing=[m for m in mods if not u.find_spec(m)]; mp=u.find_spec('python_multipart') or u.find_spec('multipart'); raise SystemExit(0 if (not missing and mp) else 1)" \
    || { \
        PIP_ARGS="--no-cache-dir"; \
        if [ -n "${PIP_INDEX_URL}" ]; then PIP_ARGS="${PIP_ARGS} -i ${PIP_INDEX_URL}"; fi; \
        if [ -n "${PIP_TRUSTED_HOST}" ]; then PIP_ARGS="${PIP_ARGS} --trusted-host ${PIP_TRUSTED_HOST}"; fi; \
        pip install ${PIP_ARGS} -r requirements.txt; \
    }
COPY . .
RUN chmod +x /app/start.sh

EXPOSE 8000
ENTRYPOINT ["/app/start.sh"]
