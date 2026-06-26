import logging
from datetime import datetime
from typing import Any, Dict

from psycopg2.extras import Json

from common.db import get_connection

logger = logging.getLogger("healthcare.audit")


def initialize_audit_table(settings: Any, table_name: str) -> None:
    conn = get_connection(settings)
    try:
        with conn:
            with conn.cursor() as cur:
                cur.execute("CREATE EXTENSION IF NOT EXISTS vector;")
                cur.execute(
                    f"""
                    CREATE TABLE IF NOT EXISTS {table_name} (
                        id SERIAL PRIMARY KEY,
                        patient_id TEXT,
                        query_type TEXT NOT NULL,
                        payload JSONB,
                        created_at TIMESTAMP WITH TIME ZONE DEFAULT CURRENT_TIMESTAMP
                    );
                    """
                )
    finally:
        conn.close()


def log_audit_event(settings: Any, table_name: str, event_type: str, payload: Dict[str, Any]) -> None:
    try:
        conn = get_connection(settings)
        with conn:
            with conn.cursor() as cur:
                # Extract patient_id from payload if present
                patient_id = payload.get("patient_id") if isinstance(payload, dict) else None
                cur.execute(
                    f"INSERT INTO {table_name} (patient_id, query_type, payload, created_at) VALUES (%s, %s, %s, %s)",
                    (patient_id, event_type, Json(payload), datetime.utcnow()),
                )
    except Exception as exc:
        logger.warning("Failed to record audit event %s: %s", event_type, exc)
    finally:
        if "conn" in locals():
            conn.close()
