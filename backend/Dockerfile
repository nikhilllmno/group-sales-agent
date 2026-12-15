# Group Sales Agent backend (FastAPI + email poller). Secrets come from the deploy environment.
FROM python:3.13-slim
COPY --from=ghcr.io/astral-sh/uv:latest /uv /usr/local/bin/uv
WORKDIR /app
COPY pyproject.toml uv.lock ./
RUN uv sync --frozen --no-dev
COPY src ./src
ENV PATH="/app/.venv/bin:$PATH" PYTHONUNBUFFERED=1
EXPOSE 8010
CMD ["uvicorn", "gsa.api:app", "--app-dir", "src", "--host", "0.0.0.0", "--port", "8010"]
