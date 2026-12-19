# AgentDesk backend for a container host such as Render (AD-147).
# Build from backend/: docker build -t agentdesk-api backend
FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    AGENTDESK_HOSTED=true

# pg_dump and pg_restore for backups (AD-149), from PostgreSQL's own apt repository so they match a Postgres 18 server.
RUN apt-get update \
    && apt-get install -y --no-install-recommends ca-certificates curl \
    && install -d /usr/share/postgresql-common/pgdg \
    && curl -fsSL -o /usr/share/postgresql-common/pgdg/apt.postgresql.org.asc https://www.postgresql.org/media/keys/ACCC4CF8.asc \
    && . /etc/os-release \
    && echo "deb [signed-by=/usr/share/postgresql-common/pgdg/apt.postgresql.org.asc] https://apt.postgresql.org/pub/repos/apt ${VERSION_CODENAME}-pgdg main" \
       > /etc/apt/sources.list.d/pgdg.list \
    && apt-get update \
    && apt-get install -y --no-install-recommends postgresql-client-18 \
    && apt-get purge -y curl \
    && apt-get autoremove -y \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /srv/agentdesk
COPY pyproject.toml ./
COPY app ./app
RUN pip install .
COPY alembic ./alembic
COPY alembic.ini ./

# Never run as root inside the container.
RUN useradd --create-home --uid 10001 agentdesk
USER agentdesk

EXPOSE 10000
# Render runs `alembic upgrade head` before each deploy (preDeployCommand in render.yaml), then this.
CMD ["python", "-m", "app.hosted"]
