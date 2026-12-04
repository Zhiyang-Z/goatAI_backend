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
    # db connection for persistence
    db_host: str
    db_port: int
    db_username: str
    db_password: str
    db_name: str

    @property
    def database_url(self) -> str:
        # aiomysql is the async driver required by SQLAlchemy's async engine
        return f"postgresql://{self.db_username}:{self.db_password}@{self.db_host}:{self.db_port}/{self.db_name}"

    # Tells pydantic-settings to load field values from the .env file
    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="forbid")

@lru_cache
def get_settings() -> Settings:
    return Settings()
