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
                        event_type TEXT NOT NULL,
                        event_timestamp TIMESTAMP WITH TIME ZONE NOT NULL,
                        payload JSONB
                    );
                    """
                )
    finally:
        conn.close()


def log_audit_event(settings: Any, table_name: str, event_type: str, payload: Dict[str, Any]) -> None:
    payload_record = {
        "event_type": event_type,
        "event_timestamp": datetime.utcnow().isoformat() + "Z",
        "payload": payload,
    }
    try:
        conn = get_connection(settings)
        with conn:
            with conn.cursor() as cur:
                cur.execute(
                    f"INSERT INTO {table_name} (event_type, event_timestamp, payload) VALUES (%s, %s, %s)",
                    (event_type, payload_record["event_timestamp"], Json(payload_record["payload"])),
                )
    except Exception as exc:
        logger.warning("Failed to record audit event %s: %s", event_type, exc)
    finally:
        if "conn" in locals():
            conn.close()
