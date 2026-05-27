from functools import lru_cache

from dotenv import load_dotenv
from pydantic_settings import BaseSettings

load_dotenv()


class BaseServiceSettings(BaseSettings):
    class Config:
        env_file = ".env"
        env_file_encoding = "utf-8"


@lru_cache()
def get_settings(settings_cls: type[BaseServiceSettings]):
    return settings_cls()
