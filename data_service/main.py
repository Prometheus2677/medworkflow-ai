import json
import time
from functools import lru_cache
from typing import Any, Dict, List, Optional

import psycopg2
from fastapi import FastAPI, HTTPException
from openai import OpenAI
from pgvector.psycopg2 import register_vector
from pydantic import BaseModel, Field
from psycopg2.extras import Json, execute_values
from dotenv import load_dotenv

from common.db import get_connection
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


class MedicationItem(BaseModel):
    name: str
    dose: Optional[str] = None
    frequency: Optional[str] = None


class LabResultItem(BaseModel):
    test: str
    value: Optional[str] = None
    units: Optional[str] = None


class PatientPayload(BaseModel):
    patient_id: str
    notes: Optional[List[str]] = Field(default_factory=list)
    medications: Optional[List[MedicationItem]] = Field(default_factory=list)
    lab_results: Optional[List[LabResultItem]] = Field(default_factory=list)
    demographics: Optional[Dict[str, Any]] = None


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


def build_chunks(payload: PatientPayload) -> List[Dict[str, Any]]:
    chunks: List[Dict[str, Any]] = []

    if payload.demographics:
        demographics_text = " ".join(
            f"{key}: {value}" for key, value in payload.demographics.items()
        )
        if demographics_text:
            chunks.append(
                {
                    "chunk": f"Patient demographics: {demographics_text}",
                    "metadata": {"type": "demographics"},
                }
            )

    for note in payload.notes:
        chunks.append({"chunk": note, "metadata": {"type": "note"}})

    for med in payload.medications:
        description = f"Medication: {med.name}"
        if med.dose:
            description += f" | Dose: {med.dose}"
        if med.frequency:
            description += f" | Frequency: {med.frequency}"
        chunks.append({"chunk": description, "metadata": {"type": "medication"}})

    for lab in payload.lab_results:
        description = f"Lab result: {lab.test}"
        if lab.value:
            description += f" | Value: {lab.value}"
        if lab.units:
            description += f" {lab.units}"
        chunks.append({"chunk": description, "metadata": {"type": "lab_result"}})

    return chunks


def embed_text(text: str) -> List[float]:
    return shared_embed_text(openai_client, settings.embedding_model, text, settings.vector_dim)


@app.on_event("startup")
def startup_event() -> None:
    initialize_database()


@app.post("/load_patient_data", response_model=LoadResponse)
def load_patient_data(payload: PatientPayload):
    chunks = build_chunks(payload)
    if not chunks:
        raise HTTPException(status_code=400, detail="No data chunks generated from patient payload.")

    records = []
    for chunk in chunks:
        embedding = embed_text(chunk["chunk"])
        records.append((payload.patient_id, chunk["chunk"], Json(chunk["metadata"]), embedding))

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
