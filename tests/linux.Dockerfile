# Disposable verification only; not a production backend image or deployment.
FROM python:3.15.1-slim-bookworm@sha256:57f8539684eacb0932ead2cb9ed1f5fc9a5995a0ed6a8cd48d6819804c9133e6
WORKDIR /lighthouse
COPY requirements-runtime.lock requirements-dev.lock ./
RUN python -m pip install --no-cache-dir -r requirements-dev.lock && python -m pip check
COPY pyproject.toml alembic.ini ./
COPY migrations ./migrations
COPY src/backend ./src/backend
COPY tests ./tests
COPY docker/openbao ./docker/openbao
COPY docker/caddy ./docker/caddy
CMD ["python", "-W", "error::ResourceWarning", "-m", "tests.verify_linux"]
