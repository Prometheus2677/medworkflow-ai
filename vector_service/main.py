import os
import time
from typing import List, Optional

import psycopg2
from fastapi import FastAPI, HTTPException
from pgvector.psycopg2 import register_vector
from pydantic import BaseModel
from dotenv import load_dotenv

try:
    from pgvector.psycopg2 import Vector
except ImportError:
    from pgvector import Vector

load_dotenv()

POSTGRES_HOST = os.getenv("POSTGRES_HOST", "localhost")
POSTGRES_PORT = int(os.getenv("POSTGRES_PORT", "5432"))
POSTGRES_DB = os.getenv("POSTGRES_DB", "healthcare")
POSTGRES_USER = os.getenv("POSTGRES_USER", "postgres")
POSTGRES_PASSWORD = os.getenv("POSTGRES_PASSWORD", "postgres")

app = FastAPI(title="Healthcare Vector Search Service")


class SearchRequest(BaseModel):
    query_embedding: List[float]
    top_k: int = 5
    patient_id: Optional[str] = None


class SearchResult(BaseModel):
    patient_id: str
    chunk: str
    metadata: Optional[dict] = None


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


@app.on_event("startup")
def startup_event() -> None:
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


@app.post("/search")
def search_vector(request: SearchRequest):
    query = request.query_embedding
    top_k = request.top_k
    if top_k < 1 or top_k > 50:
        raise HTTPException(status_code=400, detail="top_k must be between 1 and 50.")

    query_vector = Vector(query)
    conn = get_connection()
    try:
        with conn.cursor() as cur:
            if request.patient_id:
                cur.execute(
                    "SELECT patient_id, chunk, metadata FROM patient_chunks "
                    "WHERE patient_id = %s "
                    "ORDER BY embedding <=> %s LIMIT %s;",
                    (request.patient_id, query_vector, top_k),
                )
            else:
                cur.execute(
                    "SELECT patient_id, chunk, metadata FROM patient_chunks "
                    "ORDER BY embedding <=> %s LIMIT %s;",
                    (query_vector, top_k),
                )
            rows = cur.fetchall()
    finally:
        conn.close()

    return {
        "chunks": [
            {
                "patient_id": row[0],
                "chunk": row[1],
                "metadata": row[2],
            }
            for row in rows
        ]
    }
