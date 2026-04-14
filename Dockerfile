FROM python:3.12-slim

LABEL org.opencontainers.image.source="https://github.com/susy-bakaa/homecams"

ENV PYTHONDONTWRITEBYTECODE=1
ENV PYTHONUNBUFFERED=1
ENV TZ=Europe/Helsinki
ENV HOMECAMS_DB_PATH=/data/homecams.db
ENV HOMECAMS_MEDIA_ROOT=/media
ENV HOMECAMS_THUMB_ROOT=/data/thumbs

WORKDIR /code

RUN apt-get update && apt-get install -y --no-install-recommends \
    tzdata \
    ffmpeg \
    && rm -rf /var/lib/apt/lists/*

COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY app ./app

RUN mkdir -p /data /media /data/thumbs

EXPOSE 8000

CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000"]