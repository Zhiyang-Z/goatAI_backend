from functools import lru_cache
from pydantic_settings import BaseSettings, SettingsConfigDict

class Settings(BaseSettings):
    # current
    env: str
    # model configs
    model_name: str
    base_url: str
    mcp_url: str
    api_key: str
    temperature: float

    # Tells pydantic-settings to load field values from the .env file
    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="forbid")

@lru_cache
def get_settings() -> Settings:
    return Settings()
