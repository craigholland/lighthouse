FROM python:3.15.1-slim-bookworm@sha256:57f8539684eacb0932ead2cb9ed1f5fc9a5995a0ed6a8cd48d6819804c9133e6
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 PIP_NO_CACHE_DIR=1
WORKDIR /app
COPY requirements-runtime.lock ./
RUN python -m pip install --no-deps -r requirements-runtime.lock \
    && python -m pip check \
    && groupadd --gid 10001 lighthouse \
    && useradd --uid 10001 --gid 10001 --no-create-home --shell /usr/sbin/nologin lighthouse
COPY pyproject.toml alembic.ini ./
COPY migrations ./migrations
COPY src/backend ./src/backend
USER 10001:10001
EXPOSE 8000
CMD ["python", "-m", "src.backend.services.api"]
