FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
# ffmpeg is needed by faster-whisper to decode browser audio (webm/opus)
RUN apt-get update && apt-get install -y --no-install-recommends ffmpeg && rm -rf /var/lib/apt/lists/*

WORKDIR /app
COPY requirements.txt requirements-ai.txt ./
ARG INSTALL_AI=true
RUN pip install --no-cache-dir -r requirements.txt \
 && if [ "$INSTALL_AI" = "true" ]; then pip install --no-cache-dir -r requirements-ai.txt; fi

COPY medivoice ./medivoice
COPY config ./config
COPY web ./web
COPY data/knowledge ./data/knowledge

RUN useradd --create-home --uid 10001 medivoice && mkdir -p /app/data && chown -R medivoice /app/data
USER medivoice
EXPOSE 8000
CMD ["uvicorn", "medivoice.main:app", "--host", "0.0.0.0", "--port", "8000", "--proxy-headers"]
