FROM python:3.12-slim
WORKDIR /app
COPY ./worker/requirements.txt ./requirements.txt
RUN pip install --no-cache-dir -r requirements.txt
COPY . /app
CMD ["celery", "-A", "common.celery_app.app", "worker", "--loglevel=info"]
