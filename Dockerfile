FROM python:3.12-slim-bookworm

LABEL org.opencontainers.image.title="Kinoflux" \
      org.opencontainers.image.description="Cinema, Anime & Live IPTV Download Studio" \
      org.opencontainers.image.source="https://github.com/MrRykon/kinoflux"

ARG UID=1000
ARG GID=1000

ENV DEBIAN_FRONTEND=noninteractive \
    PYTHONUNBUFFERED=1 \
    KINOFLUX_DOWNLOAD_DIR=/media

RUN apt-get update && apt-get install -y --no-install-recommends \
    ca-certificates \
    ffmpeg \
    curl \
    && rm -rf /var/lib/apt/lists/*

RUN groupadd -g "${GID}" kinoflux && \
    useradd -m -u "${UID}" -g "${GID}" kinoflux

WORKDIR /app

COPY pyproject.toml LICENSE README.md ./
COPY kinoflux ./kinoflux
COPY web ./web
COPY packaging/icons ./packaging/icons

RUN pip install --no-cache-dir --upgrade pip && \
    pip install --no-cache-dir .

RUN mkdir -p /media /home/kinoflux/.kinoflux && \
    chown -R kinoflux:kinoflux /app /media /home/kinoflux/.kinoflux

VOLUME ["/media", "/home/kinoflux/.kinoflux"]

USER kinoflux

EXPOSE 8765

HEALTHCHECK --interval=30s --timeout=5s --start-period=10s --retries=3 \
    CMD curl -fsS http://127.0.0.1:8765/api/health || exit 1

CMD ["uvicorn", "kinoflux.server:app", "--host", "0.0.0.0", "--port", "8765"]
