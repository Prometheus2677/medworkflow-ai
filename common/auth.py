import json
from datetime import datetime, timedelta
from functools import lru_cache
from pathlib import Path
from typing import Any, Dict, List, Optional, Union

from jose import JWTError, jwt
from passlib.context import CryptContext
from pydantic import BaseModel

from common.settings import BaseServiceSettings

pwd_context = CryptContext(schemes=["bcrypt"], deprecated="auto")
DEFAULT_AUTH_USERS_FILE = Path(__file__).resolve().parents[1] / "api_gateway" / "auth_users.example.json"
FALLBACK_AUTH_USERS_FILE = DEFAULT_AUTH_USERS_FILE.parents[1] / DEFAULT_AUTH_USERS_FILE.name


def _find_default_auth_users_file() -> Path:
    if DEFAULT_AUTH_USERS_FILE.exists():
        return DEFAULT_AUTH_USERS_FILE
    if FALLBACK_AUTH_USERS_FILE.exists():
        return FALLBACK_AUTH_USERS_FILE
    return DEFAULT_AUTH_USERS_FILE


class User(BaseModel):
    username: str
    full_name: str
    roles: List[str]
    allowed_patient_ids: List[str]


class TokenData(BaseModel):
    username: str
    full_name: Optional[str] = None
    roles: List[str] = []
    allowed_patient_ids: List[str] = []


class AuthUser(BaseModel):
    username: str
    full_name: str
    password_hash: str
    roles: List[str]
    allowed_patient_ids: List[str]


class AuthSettings(BaseServiceSettings):
    auth_secret_key: str
    auth_algorithm: str = "HS256"
    auth_token_expires_minutes: int = 60
    auth_users_json: Optional[str] = None
    auth_users_file: Path = DEFAULT_AUTH_USERS_FILE


@lru_cache()
def get_auth_settings() -> AuthSettings:
    return AuthSettings()


def verify_password(cleartext_password: str, hashed_password: str) -> bool:
    return pwd_context.verify(cleartext_password, hashed_password)


def hash_password(cleartext_password: str) -> str:
    return pwd_context.hash(cleartext_password)


def _parse_user_store(data: Union[List[Dict[str, Any]], Dict[str, Dict[str, Any]]]) -> Dict[str, AuthUser]:
    if isinstance(data, dict):
        return {username: AuthUser(**user_data) for username, user_data in data.items()}
    return {user_data["username"]: AuthUser(**user_data) for user_data in data}


def _load_users_from_file(filepath: Path) -> Dict[str, AuthUser]:
    if not filepath.exists():
        return {}
    raw = filepath.read_text(encoding="utf-8")
    return _load_users_from_json(raw)


def _load_users_from_json(raw_json: str) -> Dict[str, AuthUser]:
    if not raw_json:
        return {}
    try:
        data = json.loads(raw_json)
    except json.JSONDecodeError as exc:
        raise ValueError("Invalid AUTH_USERS_JSON payload: must be valid JSON") from exc
    return _parse_user_store(data)


@lru_cache()
def get_user_store() -> Dict[str, AuthUser]:
    settings = get_auth_settings()
    if settings.auth_users_json:
        return _load_users_from_json(settings.auth_users_json)

    auth_file = settings.auth_users_file
    if not auth_file.exists():
        auth_file = _find_default_auth_users_file()

    return _load_users_from_file(auth_file)


def authenticate_user(username: str, password: str) -> Optional[User]:
    auth_user = get_user_store().get(username)
    if not auth_user or not verify_password(password, auth_user.password_hash):
        return None
    return User(
        username=auth_user.username,
        full_name=auth_user.full_name,
        roles=auth_user.roles,
        allowed_patient_ids=auth_user.allowed_patient_ids,
    )


def create_access_token(data: Dict[str, Any], expires_delta: Optional[timedelta] = None) -> str:
    settings = get_auth_settings()
    to_encode = data.copy()
    expire = datetime.utcnow() + (expires_delta or timedelta(minutes=settings.auth_token_expires_minutes))
    to_encode.update({"exp": expire})
    return jwt.encode(to_encode, settings.auth_secret_key, algorithm=settings.auth_algorithm)


def get_token_data(token: str) -> TokenData:
    settings = get_auth_settings()
    try:
        payload = jwt.decode(token, settings.auth_secret_key, algorithms=[settings.auth_algorithm])
        username: str = payload.get("sub")
        if username is None:
            raise JWTError("Missing subject")
        return TokenData(
            username=username,
            full_name=payload.get("full_name"),
            roles=payload.get("roles", []),
            allowed_patient_ids=payload.get("allowed_patient_ids", []),
        )
    except JWTError as exc:
        raise JWTError(f"Token validation error: {exc}") from exc


def get_user_from_token(token: str) -> User:
    token_data = get_token_data(token)
    return User(
        username=token_data.username,
        full_name=token_data.full_name or token_data.username,
        roles=token_data.roles,
        allowed_patient_ids=token_data.allowed_patient_ids,
    )


def has_role(user: User, required_roles: List[str]) -> bool:
    return any(role in user.roles for role in required_roles)


def is_allowed_for_patient(user: User, patient_id: str) -> bool:
    if "*" in user.allowed_patient_ids:
        return True
    return patient_id in user.allowed_patient_ids
