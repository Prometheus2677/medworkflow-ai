import requests
from functools import lru_cache
from typing import Any, Dict, List, Optional

from fastapi import Depends, FastAPI, HTTPException, status
from fastapi.security import OAuth2PasswordBearer, OAuth2PasswordRequestForm
from pydantic import BaseModel

from common.auth import (
    User,
    authenticate_user,
    create_access_token,
    get_user_from_token,
    has_role,
    is_allowed_for_patient,
)
from common.settings import BaseServiceSettings, get_settings


oauth2_scheme = OAuth2PasswordBearer(tokenUrl="/token")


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


def create_http_session() -> requests.Session:
    session = requests.Session()
    session.headers.update({"Connection": "close"})
    return session


class TokenResponse(BaseModel):
    access_token: str
    token_type: str


class QueryRequest(BaseModel):
    patient_id: Optional[str] = None
    question: str
    top_k: int = 5


class QueryResponse(BaseModel):
    patient_id: Optional[str] = None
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
def login(form_data: OAuth2PasswordRequestForm = Depends()):
    user = authenticate_user(form_data.username, form_data.password)
    if not user:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Incorrect username or password",
            headers={"WWW-Authenticate": "Bearer"},
        )
    access_token = create_access_token(
        data={
            "sub": user.username,
            "full_name": user.full_name,
            "roles": user.roles,
            "allowed_patient_ids": user.allowed_patient_ids,
        }
    )
    return {"access_token": access_token, "token_type": "bearer"}


@app.get("/me", response_model=User)
def read_current_user(current_user: User = Depends(get_current_user)):
    return current_user


@app.get("/patients", response_model=List[str])
def list_current_user_patients(current_user: User = Depends(get_current_user)):
    if "*" in current_user.allowed_patient_ids:
        return ["*"]
    return current_user.allowed_patient_ids


@app.post("/query", response_model=QueryResponse)
def query_patient(request: QueryRequest, current_user: User = Depends(get_current_user)):
    if not request.question.strip():
        raise HTTPException(status_code=400, detail="Question cannot be empty.")

    if request.patient_id and not is_allowed_for_patient(current_user, request.patient_id):
        raise HTTPException(status_code=403, detail="Access denied for this patient.")

    if not request.patient_id and not current_user.allowed_patient_ids:
        raise HTTPException(status_code=403, detail="No patient access assigned.")

    if not request.patient_id and "*" not in current_user.allowed_patient_ids and len(current_user.allowed_patient_ids) > 1:
        # Allow searching across all permitted patients when no patient_id is specified
        # by leaving patient_id empty.
        pass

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
        with create_http_session() as http_client:
            response = http_client.post(
                settings.ai_service_url,
                json=payload,
                timeout=settings.request_timeout,
            )
            response.raise_for_status()
    except requests.HTTPError as exc:
        detail = f"AI service error: {exc}"
        if exc.response is not None:
            detail += f" - {exc.response.text}"
        raise HTTPException(status_code=502, detail=detail)
    except requests.RequestException as exc:
        raise HTTPException(status_code=502, detail=f"AI service error: {exc}")

    return QueryResponse.parse_obj(response.json())
