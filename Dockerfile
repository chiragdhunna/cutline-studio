FROM python:3.12-slim
COPY --from=ghcr.io/astral-sh/uv:0.11.19 /uv /bin/uv
ENV PYTHONUNBUFFERED=1 UV_LINK_MODE=copy CUTLINE_DATA_DIR=/app/.cutline
RUN apt-get update && apt-get install --no-install-recommends -y ffmpeg fonts-dejavu-core \
    && rm -rf /var/lib/apt/lists/*
WORKDIR /app
COPY pyproject.toml uv.lock README.md ./
RUN uv sync --frozen --no-dev --extra whisper --no-install-project \
    && useradd --create-home --uid 10001 cutline && mkdir /app/.cutline \
    && chown cutline:cutline /app/.cutline
COPY cutline ./cutline
USER cutline
VOLUME ["/app/.cutline"]
EXPOSE 8000
CMD ["/app/.venv/bin/uvicorn", "cutline.api:app", "--host", "0.0.0.0", "--port", "8000"]
