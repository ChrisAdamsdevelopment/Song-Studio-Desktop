FROM python:3.12-slim
WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY *.py *.js *.css *.html song_studio_icons.svg cmudict.dict *.txt ./
COPY studio_art/ ./studio_art/
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
USER 10001:10001
EXPOSE 10000
CMD ["sh","-c","python -m song_studio_bootstrap && exec uvicorn song_studio_host:app --host 0.0.0.0 --port ${PORT:-10000}"]
