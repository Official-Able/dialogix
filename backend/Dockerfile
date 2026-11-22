# syntax=docker/dockerfile:1.7
FROM python:3.12-slim AS runtime

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1

WORKDIR /app

COPY pyproject.toml alembic.ini ./
COPY alembic ./alembic
COPY app ./app

RUN --mount=type=cache,target=/root/.cache/pip python -m pip install ".[postgres]"

RUN groupadd --system dialogix && useradd --system --gid dialogix --home-dir /app dialogix

USER dialogix

EXPOSE 8000

CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000"]

FROM runtime AS test
USER root
RUN --mount=type=cache,target=/root/.cache/pip python -m pip install ".[dev]"
COPY tests ./tests
USER dialogix
CMD ["python", "-m", "pytest", "-q"]

FROM runtime AS production

