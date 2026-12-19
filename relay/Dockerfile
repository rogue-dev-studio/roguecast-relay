FROM python:3.12-slim-bookworm
ENV PYTHONUNBUFFERED=1 PLAYWRIGHT_BROWSERS_PATH=/ms-playwright TZ=Asia/Jakarta
WORKDIR /app
COPY requirements.txt .
RUN apt-get update && apt-get install -y --no-install-recommends ffmpeg xvfb x11-utils ca-certificates tzdata \
    && pip install --no-cache-dir -r requirements.txt \
    && python -m playwright install --with-deps chromium \
    && rm -rf /var/lib/apt/lists/* \
    && useradd --uid 10001 --create-home --shell /bin/sh runner \
    && mkdir -p /data/browser && chown -R runner:runner /data /app \
    && chmod -R a+rX /ms-playwright
COPY --chown=runner:runner runner.py api.py ./
USER runner
ENV PORT=10000 PROFILE_DIR=/data/browser
EXPOSE 10000
CMD ["python","api.py"]
