import json
import logging
from typing import Any, Dict, List

import requests
from celery import shared_task

from common.notifications import notify
from common.settings import BaseServiceSettings, get_settings
from common.db import get_connection

logger = logging.getLogger("healthcare.workflow")


class WorkflowSettings(BaseServiceSettings):
    postgres_host: str = "postgres"
    postgres_port: int = 5432
    postgres_db: str = "healthcare"
    postgres_user: str = "postgres"
    postgres_password: str = "postgres"


settings = get_settings(WorkflowSettings)


@shared_task(bind=True, max_retries=3)
def generate_patient_insights(self, patient_id: str):
    """Call AI service to generate patient insights and notify on alerts."""
    try:
        resp = requests.post(
            "http://ai_service:8002/patient_insights",
            json={"patient_id": patient_id},
            timeout=30,
        )
        resp.raise_for_status()
        payload = resp.json()
        insights = payload.get("insights")

        # Attempt to parse JSON insights for alerts
        try:
            insights_obj = json.loads(insights) if isinstance(insights, str) else insights
        except Exception:
            insights_obj = {"summary": insights}

        alerts = insights_obj.get("alerts") if isinstance(insights_obj, dict) else None
        if alerts:
            notify("file", {"type": "alerts", "patient_id": patient_id, "alerts": alerts})

        return payload
    except requests.RequestException as exc:
        logger.exception("Failed to generate insights for %s: %s", patient_id, exc)
        raise self.retry(exc=exc, countdown=10)


@shared_task
def generate_all_patient_insights():
    """Enqueue insight generation for all known patients in DB."""
    conn = get_connection(settings)
    try:
        with conn.cursor() as cur:
            cur.execute("SELECT DISTINCT patient_id FROM patient_chunks;")
            rows = cur.fetchall()
            patient_ids = [r[0] for r in rows]
    finally:
        conn.close()

    for pid in patient_ids:
        generate_patient_insights.delay(pid)


@shared_task
def check_recent_ingestions():
    """Simple periodic check that logs recent ingestion counts and enqueues insights for recent patients."""
    conn = get_connection(settings)
    try:
        with conn.cursor() as cur:
            cur.execute(
                "SELECT patient_id, SUM(chunks_loaded) FROM ingestion_audit WHERE created_at > NOW() - INTERVAL '24 hours' GROUP BY patient_id;"
            )
            rows = cur.fetchall()
            for patient_id, count in rows:
                logger.info("Recent ingestion for %s: %s chunks", patient_id, count)
                generate_patient_insights.delay(patient_id)
    finally:
        conn.close()
