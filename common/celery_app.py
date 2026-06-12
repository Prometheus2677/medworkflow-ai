import os
from celery import Celery
from celery.schedules import crontab

# Redis settings (defaults for docker-compose)
REDIS_HOST = os.getenv("REDIS_HOST", "redis")
REDIS_PORT = os.getenv("REDIS_PORT", "6379")

BROKER_URL = f"redis://{REDIS_HOST}:{REDIS_PORT}/0"
BACKEND_URL = f"redis://{REDIS_HOST}:{REDIS_PORT}/1"

app = Celery("healthcare", broker=BROKER_URL, backend=BACKEND_URL, include=["workflow.tasks"])

app.conf.update(
    result_expires=3600,
    accept_content=["json"],
    task_serializer="json",
    result_serializer="json",
    enable_utc=True,
    timezone="UTC",
)

# Periodic schedule (local defaults)
app.conf.beat_schedule = {
    "daily-patient-insights": {
        "task": "workflow.tasks.generate_all_patient_insights",
        "schedule": crontab(hour=2, minute=0),
    },
    "hourly-ingestion-check": {
        "task": "workflow.tasks.check_recent_ingestions",
        "schedule": crontab(minute=0, hour="*/1"),
    },
}
