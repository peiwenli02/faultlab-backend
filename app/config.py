"""FaultLab 后端配置"""
from pathlib import Path
from pydantic_settings import BaseSettings, SettingsConfigDict

BASE_DIR = Path(__file__).resolve().parent.parent.parent
DATA_DIR = BASE_DIR / "data"
DB_PATH = DATA_DIR / "db" / "faultlab.sqlite"


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore")

    # DB
    database_url: str = f"sqlite:///{DB_PATH}"

    # Auth
    secret_key: str = "faultlab-dev-secret-key-change-in-prod"
    algorithm: str = "HS256"
    access_token_expire_minutes: int = 60 * 24 * 7  # 7 days

    # AI
    ai_enabled: bool = False  # 默认关闭，使用规则引擎降级
    ai_model: str = "gpt-4o-mini"
    ai_api_key: str = ""

    # Polling
    poll_interval_ms: int = 1000


settings = Settings()
DB_PATH.parent.mkdir(parents=True, exist_ok=True)
