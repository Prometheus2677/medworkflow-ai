import requests
from functools import lru_cache
from typing import Any, Dict, List

from fastapi import Depends, FastAPI, Form, HTTPException, status
from fastapi.security import OAuth2PasswordBearer
from pydantic import BaseModel

from common.auth import User, authenticate_user, create_access_token, get_user_from_token
from common.settings import BaseServiceSettings, get_settings


oauth2_scheme = OAuth2PasswordBearer(tokenUrl="/token")


class LoginRequest(BaseModel):
    username: str
    password: str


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


class TokenResponse(BaseModel):
    access_token: str
    token_type: str


class QueryRequest(BaseModel):
    patient_id: str
    question: str
    top_k: int = 5


class QueryResponse(BaseModel):
    patient_id: str
    question: str
    answer: str
    context: str


def get_current_user(token: str = Depends(oauth2_scheme)) -> User:
    try:
        return get_user_from_token(token)
    except Exception as exc:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail=f"Invalid authentication credentials: {exc}",
            headers={"WWW-Authenticate": "Bearer"},
        )


@app.post("/token", response_model=TokenResponse)
def login(username: str = Form(...), password: str = Form(...)):
    user = authenticate_user(username, password)
    if not user:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Incorrect username or password",
            headers={"WWW-Authenticate": "Bearer"},
        )
    access_token = create_access_token(
        data={
            "sub": user.username,
            "roles": user.roles,
            "allowed_patient_ids": user.allowed_patient_ids,
        }
    )
    return {"access_token": access_token, "token_type": "bearer"}


@app.post("/query", response_model=QueryResponse)
def query_patient(request: QueryRequest, current_user: User = Depends(get_current_user)):
    if not request.question.strip():
        raise HTTPException(status_code=400, detail="Question cannot be empty.")

    if "nurse" in current_user.roles and request.patient_id not in current_user.allowed_patient_ids:
        raise HTTPException(status_code=403, detail="Access denied for this patient.")

    payload = {
        "patient_id": request.patient_id,
        "question": request.question,
        "top_k": request.top_k,
        "user_context": {
            "user_id": current_user.username,
            "roles": current_user.roles,
            "allowed_patient_ids": current_user.allowed_patient_ids,
        },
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
