import json
import time
from functools import lru_cache
from typing import Any, Dict, List

import psycopg2
from fastapi import Body, FastAPI, HTTPException
from openai import OpenAI
from pydantic import BaseModel
from psycopg2.extras import Json, execute_values
from dotenv import load_dotenv

from common.db import get_connection
from common.fhir_utils import parse_patient_data
from common.openai_helpers import create_openai_client, embed_text as shared_embed_text
from common.settings import BaseServiceSettings, get_settings

load_dotenv()


class DataServiceSettings(BaseServiceSettings):
    postgres_host: str = "localhost"
    postgres_port: int = 5432
    postgres_db: str = "healthcare"
    postgres_user: str = "postgres"
    postgres_password: str = "postgres"
    openai_api_key: str = ""
    embedding_model: str = "text-embedding-3-small"
    vector_dim: int = 1536

    class Config:
        env_file = ".env"


@lru_cache()
def get_settings() -> DataServiceSettings:
    return DataServiceSettings()


settings = get_settings()
openai_client = create_openai_client(settings.openai_api_key)
app = FastAPI(title="Healthcare Data Service")


class LoadResponse(BaseModel):
    status: str
    chunks_loaded: int


def initialize_database() -> None:
    conn = get_connection(settings)
    try:
        with conn:
            with conn.cursor() as cur:
                cur.execute("CREATE EXTENSION IF NOT EXISTS vector;")
                cur.execute(
                    f"""
                    CREATE TABLE IF NOT EXISTS patient_chunks (
                        id SERIAL PRIMARY KEY,
                        patient_id TEXT NOT NULL,
                        chunk TEXT NOT NULL,
                        metadata JSONB,
                        embedding VECTOR({settings.vector_dim}) NOT NULL
                    );
                    """
                )
    finally:
        conn.close()


def build_chunks(payload: Dict[str, Any]) -> List[Dict[str, Any]]:
    parsed = parse_patient_data(payload)
    return parsed["chunks"]


def embed_text(text: str) -> List[float]:
    return shared_embed_text(openai_client, settings.embedding_model, text, settings.vector_dim)


@app.on_event("startup")
def startup_event() -> None:
    initialize_database()


@app.post("/load_patient_data", response_model=LoadResponse)
def load_patient_data(payload: Dict[str, Any] = Body(...)):
    parsed = parse_patient_data(payload)
    patient_id = parsed.get("patient_id")
    chunks = parsed.get("chunks", [])

    if not patient_id or patient_id == "unknown":
        raise HTTPException(status_code=400, detail="patient_id is required in the payload or FHIR resource.")

    if not chunks:
        raise HTTPException(status_code=400, detail="No data chunks generated from patient payload.")

    records = []
    for chunk in chunks:
        embedding = embed_text(chunk["chunk"])
        records.append((patient_id, chunk["chunk"], Json(chunk["metadata"]), embedding))

    conn = get_connection(settings)
    try:
        with conn:
            with conn.cursor() as cur:
                execute_values(
                    cur,
                    "INSERT INTO patient_chunks (patient_id, chunk, metadata, embedding) VALUES %s",
                    records,
                    template="(%s, %s, %s, %s)",
                )
    finally:
        conn.close()

    return {"status": "ok", "chunks_loaded": len(records)}
