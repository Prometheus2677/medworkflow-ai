import requests
from functools import lru_cache
from typing import Any, Dict

from fastapi import FastAPI, HTTPException
from pydantic import BaseModel

from common.settings import BaseServiceSettings, get_settings


class GatewaySettings(BaseServiceSettings):
    ai_service_url: str = "http://ai_service:8002/ask"
    request_timeout: int = 30

    class Config:
        env_file = ".env"


@lru_cache()
def get_settings() -> GatewaySettings:
    return GatewaySettings()


settings = get_settings()
app = FastAPI(title="Healthcare API Gateway")
http_client = requests.Session()


class QueryRequest(BaseModel):
    patient_id: str
    question: str
    top_k: int = 5


class QueryResponse(BaseModel):
    patient_id: str
    question: str
    answer: str
    context: str


@app.post("/query", response_model=QueryResponse)
def query_patient(request: QueryRequest):
    if not request.question.strip():
        raise HTTPException(status_code=400, detail="Question cannot be empty.")

    payload = {
        "patient_id": request.patient_id,
        "question": request.question,
        "top_k": request.top_k,
    }

    try:
        response = http_client.post(
            settings.ai_service_url,
            json=payload,
            timeout=settings.request_timeout,
        )
        response.raise_for_status()
    except requests.RequestException as exc:
        raise HTTPException(status_code=502, detail=f"AI service error: {exc}")

    return QueryResponse.parse_obj(response.json())
