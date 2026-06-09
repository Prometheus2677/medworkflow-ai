import os
from datetime import datetime, timedelta
from typing import Any, Dict, List, Optional

from jose import JWTError, jwt
from pydantic import BaseModel

SECRET_KEY = os.getenv("AUTH_SECRET_KEY", "change-me")
ALGORITHM = os.getenv("AUTH_ALGORITHM", "HS256")
ACCESS_TOKEN_EXPIRE_MINUTES = int(os.getenv("AUTH_TOKEN_EXPIRE_MINUTES", "60"))


class User(BaseModel):
    username: str
    full_name: str
    roles: List[str]
    allowed_patient_ids: List[str]


class TokenData(BaseModel):
    username: str
    roles: List[str]
    allowed_patient_ids: List[str]


USERS: Dict[str, Dict[str, Any]] = {
    "doctor1": {
        "username": "doctor1",
        "full_name": "Dr. Alice",
        "password": "doctorpass",
        "roles": ["doctor"],
        "allowed_patient_ids": ["patient-001", "patient-002", "*"],
    },
    "nurse1": {
        "username": "nurse1",
        "full_name": "Nurse Joy",
        "password": "nursepass",
        "roles": ["nurse"],
        "allowed_patient_ids": ["patient-001"],
    },
    "admin": {
        "username": "admin",
        "full_name": "Admin User",
        "password": "adminpass",
        "roles": ["admin"],
        "allowed_patient_ids": ["*"],
    },
}


def authenticate_user(username: str, password: str) -> Optional[User]:
    user_data = USERS.get(username)
    if not user_data or user_data.get("password") != password:
        return None
    return User(
        username=user_data["username"],
        full_name=user_data["full_name"],
        roles=user_data["roles"],
        allowed_patient_ids=user_data["allowed_patient_ids"],
    )


def create_access_token(data: Dict[str, Any], expires_delta: Optional[timedelta] = None) -> str:
    to_encode = data.copy()
    expire = datetime.utcnow() + (expires_delta or timedelta(minutes=ACCESS_TOKEN_EXPIRE_MINUTES))
    to_encode.update({"exp": expire})
    return jwt.encode(to_encode, SECRET_KEY, algorithm=ALGORITHM)


def get_token_data(token: str) -> TokenData:
    try:
        payload = jwt.decode(token, SECRET_KEY, algorithms=[ALGORITHM])
        username: str = payload.get("sub")
        roles: List[str] = payload.get("roles", [])
        allowed_patient_ids: List[str] = payload.get("allowed_patient_ids", [])
        if username is None:
            raise JWTError("Missing subject")
    except JWTError as exc:
        raise JWTError(f"Token validation error: {exc}") from exc
    return TokenData(username=username, roles=roles, allowed_patient_ids=allowed_patient_ids)


def get_user_from_token(token: str) -> User:
    token_data = get_token_data(token)
    return User(
        username=token_data.username,
        full_name=token_data.username,
        roles=token_data.roles,
        allowed_patient_ids=token_data.allowed_patient_ids,
    )
