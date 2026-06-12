import logging
from functools import lru_cache
from typing import Any, Dict, List, Optional

from fastapi import FastAPI, HTTPException
from pgvector import Vector
from pydantic import BaseModel

from common.audit import log_audit_event
from common.db import get_connection
from common.settings import BaseServiceSettings, get_settings


class VectorServiceSettings(BaseServiceSettings):
    postgres_host: str = "localhost"
    postgres_port: int = 5432
    postgres_db: str = "healthcare"
    postgres_user: str = "postgres"
    postgres_password: str = "postgres"
    vector_dim: int = 1536

    class Config:
        env_file = ".env"


@lru_cache()
def get_settings() -> VectorServiceSettings:
    return VectorServiceSettings()


settings = get_settings()
logger = logging.getLogger("healthcare.vector_service")
logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s %(message)s")
app = FastAPI(title="Healthcare Vector Search Service")


class SearchRequest(BaseModel):
    query_embedding: List[float]
    top_k: int = 5
    patient_id: Optional[str] = None
    user_context: Optional[Dict[str, Any]] = None


class SearchResult(BaseModel):
    patient_id: str
    chunk: str
    metadata: Optional[Dict[str, Any]] = None


class SearchResponse(BaseModel):
    chunks: List[SearchResult]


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
                    CREATE TABLE IF NOT EXISTS search_audit (
                        id SERIAL PRIMARY KEY,
                        patient_id TEXT,
                        top_k INT,
                        allowed_patient_ids JSONB,
                        results_count INT,
                        created_at TIMESTAMP WITH TIME ZONE DEFAULT NOW()
                    );
                    """
                )
    finally:
        conn.close()


@app.on_event("startup")
def startup_event() -> None:
    initialize_database()


def log_search(request: SearchRequest, results_count: int) -> None:
    logger.info("Vector search patient_id=%s top_k=%s results=%s", request.patient_id, request.top_k, results_count)
    log_audit_event(
        settings,
        "search_audit",
        {
            "patient_id": request.patient_id,
            "top_k": request.top_k,
            "allowed_patient_ids": request.user_context.get("allowed_patient_ids") if request.user_context else None,
            "results_count": results_count,
        },
    )


@app.post("/search", response_model=SearchResponse)
def search_vector(request: SearchRequest):
    if request.top_k < 1 or request.top_k > 50:
        raise HTTPException(status_code=400, detail="top_k must be between 1 and 50.")

    if len(request.query_embedding) != settings.vector_dim:
        raise HTTPException(
            status_code=400,
            detail=f"Embedding length must be {settings.vector_dim}, got {len(request.query_embedding)}.",
        )

    allowed_patient_ids = None
    if request.user_context:
        allowed_patient_ids = request.user_context.get("allowed_patient_ids")
        if allowed_patient_ids and request.patient_id:
            has_full_access = "*" in allowed_patient_ids
            if not has_full_access and request.patient_id not in allowed_patient_ids:
                raise HTTPException(status_code=403, detail="Access denied for this patient.")

    query_vector = Vector(request.query_embedding)
    conn = get_connection(settings)
    try:
        with conn.cursor() as cur:
            if request.patient_id:
                cur.execute(
                    "SELECT patient_id, chunk, metadata FROM patient_chunks "
                    "WHERE patient_id = %s "
                    "ORDER BY embedding <=> %s LIMIT %s;",
                    (request.patient_id, query_vector, request.top_k),
                )
            elif allowed_patient_ids and "*" not in allowed_patient_ids:
                cur.execute(
                    "SELECT patient_id, chunk, metadata FROM patient_chunks "
                    "WHERE patient_id = ANY(%s) "
                    "ORDER BY embedding <=> %s LIMIT %s;",
                    (allowed_patient_ids, query_vector, request.top_k),
                )
            else:
                cur.execute(
                    "SELECT patient_id, chunk, metadata FROM patient_chunks "
                    "ORDER BY embedding <=> %s LIMIT %s;",
                    (query_vector, request.top_k),
                )
            rows = cur.fetchall()
    finally:
        conn.close()

    result = [{"patient_id": row[0], "chunk": row[1], "metadata": row[2]} for row in rows]
    log_search(request, len(result))
    return {"chunks": result}
