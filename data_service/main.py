import json
import logging
from functools import lru_cache
from typing import Any, Dict, List, Optional

import requests
from fastapi import Body, FastAPI, HTTPException
from openai import OpenAI
from pydantic import BaseModel
from psycopg2.extras import Json, execute_values
from dotenv import load_dotenv

from common.audit import log_audit_event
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
    fhir_server_url: str = "http://fhir_server:8080/fhir"

    class Config:
        env_file = ".env"


@lru_cache()
def get_settings() -> DataServiceSettings:
    return DataServiceSettings()


settings = get_settings()
openai_client = create_openai_client(settings.openai_api_key)
http_session = requests.Session()
logger = logging.getLogger("healthcare.data_service")
logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s %(message)s")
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
                cur.execute(
                    """
                    CREATE TABLE IF NOT EXISTS ingestion_audit (
                        id SERIAL PRIMARY KEY,
                        patient_id TEXT NOT NULL,
                        source TEXT NOT NULL,
                        chunks_loaded INT NOT NULL,
                        metadata JSONB,
                        created_at TIMESTAMP WITH TIME ZONE DEFAULT NOW()
                    );
                    """
                )
    finally:
        conn.close()


def fetch_fhir_resource(path: str, params: Optional[Dict[str, str]] = None) -> Dict[str, Any]:
    url = f"{settings.fhir_server_url.rstrip('/')}/{path.lstrip('/')}"
    try:
        response = http_session.get(url, params=params, timeout=15)
        response.raise_for_status()
        return response.json()
    except requests.RequestException as exc:
        logger.error("FHIR fetch failed for %s: %s", path, exc)
        raise HTTPException(status_code=502, detail=f"FHIR server error fetching {path}: {exc}")


def fetch_fhir_bundle_for_patient(patient_id: str) -> Dict[str, Any]:
    resources: List[Dict[str, Any]] = []
    patient = fetch_fhir_resource(f"Patient/{patient_id}")
    resources.append(patient)

    search_resources = [
        ("Observation", {"subject": f"Patient/{patient_id}"}),
        ("Condition", {"subject": f"Patient/{patient_id}"}),
        ("AllergyIntolerance", {"patient": f"Patient/{patient_id}"}),
        ("MedicationStatement", {"subject": f"Patient/{patient_id}"}),
        ("MedicationRequest", {"patient": f"Patient/{patient_id}"}),
        ("DiagnosticReport", {"subject": f"Patient/{patient_id}"}),
        ("Encounter", {"subject": f"Patient/{patient_id}"}),
        ("Procedure", {"subject": f"Patient/{patient_id}"}),
        ("DocumentReference", {"patient": f"Patient/{patient_id}"}),
    ]

    for resource_name, params in search_resources:
        bundle = fetch_fhir_resource(resource_name, params=params)
        for entry in bundle.get("entry", []):
            if resource := entry.get("resource"):
                resources.append(resource)

    return {"resourceType": "Bundle", "type": "collection", "entry": [{"resource": resource} for resource in resources]}


def log_ingestion(patient_id: str, source: str, chunks_loaded: int, metadata: Dict[str, Any]) -> None:
    logger.info("Ingested patient %s from %s with %s chunks", patient_id, source, chunks_loaded)
    conn = get_connection(settings)
    try:
        with conn:
            with conn.cursor() as cur:
                cur.execute(
                    "INSERT INTO ingestion_audit (patient_id, source, chunks_loaded, metadata) VALUES (%s, %s, %s, %s)",
                    (patient_id, source, chunks_loaded, Json(metadata)),
                )
    finally:
        conn.close()


def ingest_payload(payload: Dict[str, Any], source: str = "payload") -> LoadResponse:
    parsed = parse_patient_data(payload)
    patient_id = parsed.get("patient_id")
    chunks = parsed.get("chunks", [])

    if not patient_id or patient_id == "unknown":
        raise HTTPException(status_code=400, detail="patient_id is required in the payload or FHIR resource.")

    if not chunks:
        raise HTTPException(status_code=400, detail="No data chunks generated from patient payload.")

    records = []
    for chunk in chunks:
        embedding = shared_embed_text(openai_client, settings.embedding_model, chunk["chunk"], settings.vector_dim)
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

    log_ingestion(patient_id, source, len(records), {"source": source, "patient_id": patient_id})
    return LoadResponse(status="ok", chunks_loaded=len(records))


@app.on_event("startup")
def startup_event() -> None:
    initialize_database()


@app.post("/load_patient_data", response_model=LoadResponse)
def load_patient_data(payload: Dict[str, Any] = Body(...)):
    return ingest_payload(payload, source="payload")


@app.post("/load_patient_bundle", response_model=LoadResponse)
def load_patient_bundle(payload: Dict[str, Any] = Body(...)):
    return ingest_payload(payload, source="bundle")


@app.post("/load_patient_from_fhir/{patient_id}", response_model=LoadResponse)
def load_patient_from_fhir(patient_id: str):
    bundle = fetch_fhir_bundle_for_patient(patient_id)
    return ingest_payload(bundle, source="fhir_server")
