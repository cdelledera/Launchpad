FROM python:3.12-slim
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 LAUNCHPAD_DATA=/data
WORKDIR /app
RUN apt-get update && apt-get install -y --no-install-recommends ffmpeg fonts-dejavu-core && rm -r /var/lib/apt/lists/*
COPY requirements.txt .
RUN python -m pip install --no-cache-dir -r requirements.txt && useradd --uid 10001 --create-home launchpad && install -d -o launchpad -g launchpad -m 0700 /data /vault /vault/credentials
COPY --chown=launchpad:launchpad . .
USER launchpad
CMD ["gunicorn","--bind","0.0.0.0:8800","--workers","2","--threads","4","--timeout","120","launchpad.app:application"]
