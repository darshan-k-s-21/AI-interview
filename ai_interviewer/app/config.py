from pathlib import Path

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


PROJECT_ROOT = Path(__file__).resolve().parents[2]


class Settings(BaseSettings):
    app_name: str = "Prepwise"
    debug: bool = False
    database_url: str = f"sqlite:///{PROJECT_ROOT / 'ai_interviewer.db'}"
    upload_dir: Path = PROJECT_ROOT / "private_uploads"
    max_upload_bytes: int = 5 * 1024 * 1024
    groq_api_key: str = ""
    groq_model: str = "openai/gpt-oss-20b"
    groq_timeout_seconds: float = 45
    interview_question_count: int = 8
    beyond_presence_api_key: str = Field(default="", validation_alias="BEY_API_KEY")
    beyond_presence_agent_id: str = ""
    beyond_presence_api_url: str = "https://api.bey.dev"
    speech_to_text_provider: str = "browser"
    text_to_speech_provider: str = "browser"

    model_config = SettingsConfigDict(
        env_file=PROJECT_ROOT / ".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )


settings = Settings()
settings.upload_dir.mkdir(parents=True, exist_ok=True)
