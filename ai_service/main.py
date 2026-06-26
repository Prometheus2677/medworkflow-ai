import json
import logging
from functools import lru_cache
from typing import Any, Dict, List, Optional

import requests
from fastapi import FastAPI, HTTPException
from openai import OpenAI
from pydantic import BaseModel

from common.audit import log_audit_event
from common.db import get_connection
from common.openai_helpers import create_openai_client, embed_text
from common.settings import BaseServiceSettings, get_settings


class AIServiceSettings(BaseServiceSettings):
    openai_api_key: str = ""
    vector_service_url: str = "http://vector_service:8001/search"
    embedding_model: str = "text-embedding-3-small"
    vector_dim: int = 1536
    llm_model: str = "gpt-3.5-turbo"
    vector_timeout: int = 30
    postgres_host: str = "localhost"
    postgres_port: int = 5432
    postgres_db: str = "healthcare"
    postgres_user: str = "postgres"
    postgres_password: str = "postgres"

    class Config:
        env_file = ".env"


@lru_cache()
def get_settings() -> AIServiceSettings:
    return AIServiceSettings()


settings = get_settings()
openai_client = create_openai_client(settings.openai_api_key)
vector_session = requests.Session()
logger = logging.getLogger("healthcare.ai_service")
logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s %(message)s")
app = FastAPI(title="Healthcare AI Service")


class AskRequest(BaseModel):
    patient_id: Optional[str] = None
    question: str
    top_k: int = 5
    user_context: Optional[Dict[str, Any]] = None


class AskResponse(BaseModel):
    patient_id: Optional[str] = None
    question: str
    answer: str
    context: str


class InsightRequest(BaseModel):
    patient_id: Optional[str] = None
    top_k: int = 10
    user_context: Optional[Dict[str, Any]] = None


class InsightResponse(BaseModel):
    patient_id: Optional[str] = None
    insights: str
    context: str


class VectorSearchResult(BaseModel):
    patient_id: str
    chunk: str
    metadata: Optional[Dict[str, Any]] = None


class VectorSearchResponse(BaseModel):
    chunks: List[VectorSearchResult]


def build_prompt(context: str, question: str) -> str:
    return (
        "You are a healthcare assistant. Use only the information provided from the patient record to answer the user question. "
        "If the answer cannot be found in the context, say that the information is unavailable.\n\n"
        f"Patient context:\n{context}\n\nQuestion: {question}\nAnswer:"
    )


def build_insight_prompt(context: str) -> str:
    return (
        "You are a healthcare assistant. Review the patient context and return a valid JSON object with keys: summary, alerts, and recommendations. "
        "Use only the provided data and do not invent new patient facts.\n\n"
        f"Patient context:\n{context}\n\nRespond with JSON only."
    )


def get_question_embedding(question: str) -> List[float]:
    return embed_text(openai_client, settings.embedding_model, question, settings.vector_dim)


def query_vector_service(
    question_embedding: List[float],
    patient_id: Optional[str],
    top_k: int,
    user_context: Optional[Dict[str, Any]] = None,
) -> VectorSearchResponse:
    payload: Dict[str, Any] = {
        "query_embedding": question_embedding,
        "top_k": top_k,
    }
    if patient_id is not None:
        payload["patient_id"] = patient_id
    if user_context is not None:
        payload["user_context"] = user_context

    response = vector_session.post(settings.vector_service_url, json=payload, timeout=settings.vector_timeout)
    response.raise_for_status()
    return VectorSearchResponse.parse_obj(response.json())


def create_answer(context: str, question: str) -> str:
    prompt = build_prompt(context, question)
    completion = openai_client.chat.completions.create(
        model=settings.llm_model,
        messages=[{"role": "user", "content": prompt}],
        max_tokens=400,
        temperature=0.2,
    )

    choice = completion.choices[0].message
    if isinstance(choice, dict):
        return choice.get("content", "").strip()

    return getattr(choice, "content", "").strip()


def create_insights(context: str) -> str:
    prompt = build_insight_prompt(context)
    completion = openai_client.chat.completions.create(
        model=settings.llm_model,
        messages=[{"role": "user", "content": prompt}],
        max_tokens=500,
        temperature=0.2,
    )
    content = completion.choices[0].message
    if isinstance(content, dict):
        content = content.get("content", "")
    else:
        content = getattr(content, "content", "")

    content_text = content.strip()
    try:
        payload = json.loads(content_text)
        summary = payload.get("summary", "")
        alerts = payload.get("alerts", "")
        recommendations = payload.get("recommendations", "")
        return json.dumps({"summary": summary, "alerts": alerts, "recommendations": recommendations}, ensure_ascii=False)
    except json.JSONDecodeError:
        logger.warning("Insight response was not valid JSON, returning raw text.")
        return content_text


def log_query(request: AskRequest | InsightRequest, result_type: str) -> None:
    logger.info("AI %s for patient=%s top_k=%s", result_type, request.patient_id, request.top_k)
    log_audit_event(
        settings,
        "query_audit",
        result_type,
        {
            "patient_id": request.patient_id,
            "top_k": request.top_k,
            "user_context": request.user_context,
        },
    )


def initialize_database() -> None:
    conn = get_connection(settings)
    try:
        with conn:
            with conn.cursor() as cur:
                cur.execute(
                    """
                    CREATE TABLE IF NOT EXISTS query_audit (
                        id SERIAL PRIMARY KEY,
                        patient_id TEXT,
                        query_type TEXT NOT NULL,
                        payload JSONB,
                        created_at TIMESTAMP WITH TIME ZONE DEFAULT NOW()
                    );
                    """
                )
    finally:
        conn.close()


@app.on_event("startup")
def startup_event() -> None:
    initialize_database()


@app.post("/ask", response_model=AskResponse)
def ask_question(request: AskRequest):
    if not request.question.strip():
        raise HTTPException(status_code=400, detail="Question cannot be empty.")

    try:
        question_embedding = get_question_embedding(request.question)
    except Exception as exc:
        raise HTTPException(status_code=500, detail=f"Failed to compute embedding: {exc}")

    try:
        vector_response = query_vector_service(
            question_embedding,
            request.patient_id,
            request.top_k,
            request.user_context,
        )
    except requests.RequestException as exc:
        raise HTTPException(status_code=502, detail=f"Vector service error: {exc}")
    except Exception as exc:
        raise HTTPException(status_code=500, detail=f"Vector service error: {exc}")

    if not vector_response.chunks:
        raise HTTPException(status_code=404, detail="No relevant patient data found.")

    context = "\n\n".join(result.chunk for result in vector_response.chunks)

    try:
        answer = create_answer(context, request.question)
    except Exception as exc:
        error_msg = str(exc)
        if "API key" in error_msg or "authentication" in error_msg.lower():
            raise HTTPException(status_code=500, detail="OpenAI API key not configured. Set OPENAI_API_KEY in .env")
        raise HTTPException(status_code=502, detail=f"OpenAI error: {error_msg}")

    log_query(request, "ask")
    return {
        "patient_id": request.patient_id,
        "question": request.question,
        "answer": answer,
        "context": context,
    }


@app.get("/health")
def health_check():
    return {"status": "ok"}


@app.post("/patient_insights", response_model=InsightResponse)
def patient_insights(request: InsightRequest):
    try:
        question_embedding = get_question_embedding("Summarize the patient's current condition, note any alerts, and recommend follow-up tasks.")
    except Exception as exc:
        raise HTTPException(status_code=500, detail=f"Failed to compute embedding: {exc}")

    try:
        vector_response = query_vector_service(
            question_embedding,
            request.patient_id,
            request.top_k,
            request.user_context,
        )
    except requests.RequestException as exc:
        raise HTTPException(status_code=502, detail=f"Vector service error: {exc}")
    except Exception as exc:
        raise HTTPException(status_code=500, detail=f"Vector service error: {exc}")

    if not vector_response.chunks:
        raise HTTPException(status_code=404, detail="No relevant patient data found.")

    context = "\n\n".join(result.chunk for result in vector_response.chunks)

    try:
        insights = create_insights(context)
    except Exception as exc:
        error_msg = str(exc)
        if "API key" in error_msg or "authentication" in error_msg.lower():
            raise HTTPException(status_code=500, detail="OpenAI API key not configured. Set OPENAI_API_KEY in .env")
        raise HTTPException(status_code=502, detail=f"OpenAI error: {error_msg}")

    log_query(request, "patient_insights")
    return {
        "patient_id": request.patient_id,
        "insights": insights,
        "context": context,
    }
