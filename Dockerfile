FROM python:3.12-slim
COPY --from=ghcr.io/astral-sh/uv:0.11.26 /uv /usr/local/bin/uv
WORKDIR /srv
COPY pyproject.toml uv.lock ./
RUN uv sync --locked --no-dev && useradd --create-home reviews && mkdir /data && chown reviews /data
ENV PATH="/srv/.venv/bin:$PATH" PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
COPY alembic.ini ./
COPY migrations migrations
COPY app app
USER reviews
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000"]
