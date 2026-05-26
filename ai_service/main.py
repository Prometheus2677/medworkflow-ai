import os
from typing import List

import requests
from fastapi import FastAPI, HTTPException
from pydantic import BaseModel
from dotenv import load_dotenv
from openai import OpenAI

load_dotenv()

OPENAI_API_KEY = os.getenv("OPENAI_API_KEY", "")
VECTOR_SERVICE_URL = os.getenv("VECTOR_SERVICE_URL", "http://vector_service:8001/search")
EMBEDDING_MODEL = os.getenv("EMBEDDING_MODEL", "text-embedding-3-large")
VECTOR_DIM = int(os.getenv("VECTOR_DIM", "3072"))
LLM_MODEL = os.getenv("LLM_MODEL", "gpt-4o-mini")

openai_client = OpenAI(api_key=OPENAI_API_KEY)
app = FastAPI(title="Healthcare AI Service")


class AskRequest(BaseModel):
    patient_id: str
    question: str
    top_k: int = 5


@app.post("/ask")
def ask_question(request: AskRequest):
    if not request.question.strip():
        raise HTTPException(status_code=400, detail="Question cannot be empty.")

    try:
        vector_payload = {
            "query_embedding": get_question_embedding(request.question),
            "patient_id": request.patient_id,
            "top_k": request.top_k,
        }
        vector_response = requests.post(VECTOR_SERVICE_URL, json=vector_payload, timeout=30)
        vector_response.raise_for_status()
        vector_data = vector_response.json()
    except requests.RequestException as exc:
        raise HTTPException(status_code=502, detail=f"Vector service error: {exc}")
    except Exception as exc:
        raise HTTPException(status_code=500, detail=f"Failed to get question embedding: {str(exc)}")

    chunks = vector_data.get("chunks", [])
    if not chunks:
        raise HTTPException(status_code=404, detail="No relevant patient data found.")

    context = "\n\n".join(item["chunk"] for item in chunks)
    prompt = (
        "You are a healthcare assistant. Use only the information provided from the patient record to answer the user question. "
        "If the answer cannot be found in the context, say that the information is unavailable.\n\n"
        f"Patient context:\n{context}\n\nQuestion: {request.question}\nAnswer:"
    )

    try:
        completion = openai_client.chat.completions.create(
            model=LLM_MODEL,
            messages=[{"role": "user", "content": prompt}],
            max_tokens=400,
            temperature=0.2,
        )
        message = completion.choices[0].message
        if isinstance(message, dict):
            answer = message.get("content", "").strip()
        else:
            answer = getattr(message, "content", "").strip()
    except Exception as exc:
        error_msg = str(exc)
        if "API key" in error_msg or "authentication" in error_msg.lower():
            raise HTTPException(status_code=500, detail="OpenAI API key not configured. Set OPENAI_API_KEY in .env")
        raise HTTPException(status_code=502, detail=f"OpenAI error: {error_msg}")

    return {
        "patient_id": request.patient_id,
        "question": request.question,
        "answer": answer,
        "context": context,
    }


def get_question_embedding(question: str) -> List[float]:
    response = openai_client.embeddings.create(model=EMBEDDING_MODEL, input=question)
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
