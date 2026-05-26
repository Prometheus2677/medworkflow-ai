import json
import os
import time
from typing import Any, Dict, List, Optional

import openai
import psycopg2
from fastapi import FastAPI, HTTPException
from pgvector.psycopg2 import register_vector
from pydantic import BaseModel, Field
from psycopg2.extras import execute_values
from dotenv import load_dotenv

load_dotenv()

POSTGRES_HOST = os.getenv("POSTGRES_HOST", "localhost")
POSTGRES_PORT = int(os.getenv("POSTGRES_PORT", "5432"))
POSTGRES_DB = os.getenv("POSTGRES_DB", "healthcare")
POSTGRES_USER = os.getenv("POSTGRES_USER", "postgres")
POSTGRES_PASSWORD = os.getenv("POSTGRES_PASSWORD", "postgres")
OPENAI_API_KEY = os.getenv("OPENAI_API_KEY", "")
EMBEDDING_MODEL = os.getenv("EMBEDDING_MODEL", "text-embedding-3-large")
VECTOR_DIM = 3072

openai.api_key = OPENAI_API_KEY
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


def get_connection(retries: int = 5, delay: float = 2.0) -> psycopg2.extensions.connection:
    """Connect to PostgreSQL with retries."""
    last_error = None
    for attempt in range(retries):
        try:
            conn = psycopg2.connect(
                host=POSTGRES_HOST,
                port=POSTGRES_PORT,
                dbname=POSTGRES_DB,
                user=POSTGRES_USER,
                password=POSTGRES_PASSWORD,
            )
            try:
                register_vector(conn)
            except psycopg2.ProgrammingError:
                # Vector extension not ready yet, retry
                conn.close()
                raise
            return conn
        except (psycopg2.OperationalError, psycopg2.ProgrammingError) as e:
            last_error = e
            if attempt < retries - 1:
                print(f"Attempt {attempt + 1} failed, retrying in {delay}s...")
                time.sleep(delay)
    raise Exception(f"Failed to connect to PostgreSQL after {retries} attempts: {last_error}")


def initialize_database() -> None:
    conn = get_connection()
    try:
        with conn:
            with conn.cursor() as cur:
                cur.execute("CREATE EXTENSION IF NOT EXISTS vector;")
                cur.execute(
                    """
                    CREATE TABLE IF NOT EXISTS patient_chunks (
                        id SERIAL PRIMARY KEY,
                        patient_id TEXT NOT NULL,
                        chunk TEXT NOT NULL,
                        metadata JSONB,
                        embedding VECTOR(3072) NOT NULL
                    );
                    """
                )
    finally:
        conn.close()


def create_chunk_text(payload: PatientPayload) -> List[Dict[str, Any]]:
    chunks: List[Dict[str, Any]] = []

    if payload.demographics:
        demographics_text = " ".join(
            f"{key}: {value}" for key, value in payload.demographics.items()
        )
        if demographics_text:
            chunks.append({"chunk": f"Patient demographics: {demographics_text}", "metadata": {"type": "demographics"}})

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
    response = openai.embeddings.create(input=text, model=EMBEDDING_MODEL)
    if hasattr(response, "data"):
        embedding = response.data[0].embedding
    else:
        embedding = response["data"][0]["embedding"]

    if hasattr(embedding, "__iter__") and not isinstance(embedding, (str, bytes)):
        embedding = list(embedding)
    else:
        raise ValueError("Unexpected embedding type returned by OpenAI")

    if len(embedding) != VECTOR_DIM:
        raise ValueError(f"Embedding dimension mismatch: expected {VECTOR_DIM}, got {len(embedding)}")

    return embedding


@app.on_event("startup")
def startup_event() -> None:
    initialize_database()


@app.post("/load_patient_data")
def load_patient_data(payload: PatientPayload):
    chunks = create_chunk_text(payload)
    if not chunks:
        raise HTTPException(status_code=400, detail="No data chunks generated from patient payload.")

    records = []
    for chunk in chunks:
        embedding = embed_text(chunk["chunk"])
        records.append((payload.patient_id, chunk["chunk"], json.dumps(chunk.get("metadata", {})), embedding))

    conn = get_connection()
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
