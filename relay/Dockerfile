FROM python:3.12-slim
RUN apt-get update && apt-get install -y --no-install-recommends ffmpeg ca-certificates && rm -rf /var/lib/apt/lists/*
WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
RUN useradd --system --uid 10001 --create-home relay
COPY relay.py .
USER relay
ENV RELAY_HOST=0.0.0.0 RELAY_PORT=8765 PYTHONUNBUFFERED=1
EXPOSE 8765
CMD ["python","relay.py"]
