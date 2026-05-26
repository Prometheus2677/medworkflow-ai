import os

import requests
from fastapi import FastAPI, HTTPException
from pydantic import BaseModel
from dotenv import load_dotenv

load_dotenv()

AI_SERVICE_URL = os.getenv("AI_SERVICE_URL", "http://ai_service:8002/ask")
app = FastAPI(title="Healthcare API Gateway")


class QueryRequest(BaseModel):
    patient_id: str
    question: str


@app.post("/query")
def query_patient(request: QueryRequest):
    if not request.question.strip():
        raise HTTPException(status_code=400, detail="Question cannot be empty.")

    try:
        response = requests.post(
            AI_SERVICE_URL,
            json={
                "patient_id": request.patient_id,
                "question": request.question,
            },
            timeout=30,
        )
        response.raise_for_status()
    except requests.RequestException as exc:
        raise HTTPException(status_code=502, detail=f"AI service error: {exc}")

    return response.json()
