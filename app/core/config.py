from typing import Literal, List
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    APP_ENV: str = "development"
    APP_DEBUG: bool = True

    ACTIVE_MODEL: Literal["claude", "openai", "huggingface"] = "openai"

    ANTHROPIC_API_KEY: str = ""
    CLAUDE_MODEL: str = "claude-opus-4-6"

    OPENAI_API_KEY: str = ""
    OPENAI_MODEL: str = "gpt-4o"

    HUGGINGFACE_API_TOKEN: str = ""
    HUGGINGFACE_MODEL: str = "mistralai/Mistral-7B-Instruct-v0.2"

    # ── Knowledge base / interview generation settings ──────────────

    # Supported job roles (must match a YAML file in app/knowledge_base/packs/)
    SUPPORTED_ROLES: List[str] = [
        "software_engineer",
        "ai_engineer",
        "system_designer",
        "machine_learning_engineer",
    ]

    # Total questions per interview (distributed across competencies by weight)
    TOTAL_QUESTIONS: int = 10

    # Maximum follow-ups allowed per main question
    MAX_FOLLOWUPS_PER_QUESTION: int = 2

    # Score threshold (out of 5.0) above which we skip follow-ups
    # 3.5 / 5.0 = 70% — matches the "70% of expected response" rule
    SCORE_THRESHOLD: float = 3.5


settings = Settings()
