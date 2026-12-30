"""Settings, read once from the environment (and .env in development)."""

import os
from dataclasses import dataclass, field
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


@dataclass(frozen=True)
class Settings:
    llm_provider: str = "none"  # none, or a key of app.models.PROVIDERS
    llm_model: str = ""
    llm_api_key: str = field(default="", repr=False)
    llm_base_url: str = ""
    daily_ai_limit: int = 200  # questions a day across all visitors, then quote-only
    retriever: str = "lexical"  # lexical | hybrid
    policy_dir: Path = ROOT / "data" / "policies"
    gap_db: Path = ROOT / "var" / "gaps.db"
    gap_retention_days: int = 90
    hr_admin_token: str = field(default="", repr=False)
    hr_contact: str = "people@acacia.example"
    rate_limit_per_minute: int = 20

    def __post_init__(self) -> None:
        if self.retriever not in {"lexical", "hybrid"}:
            raise ValueError(f"RETRIEVER must be lexical or hybrid, not {self.retriever!r}")


def load_settings() -> Settings:
    from dotenv import load_dotenv  # not available in the browser demo

    load_dotenv(ROOT / ".env")
    d = Settings()
    env = os.environ.get
    return Settings(
        llm_provider=(env("LLM_PROVIDER") or d.llm_provider).lower(),
        llm_model=env("LLM_MODEL") or d.llm_model,
        llm_api_key=env("LLM_API_KEY") or "",
        llm_base_url=env("LLM_BASE_URL") or "",
        daily_ai_limit=int(env("DAILY_AI_LIMIT") or d.daily_ai_limit),
        retriever=env("RETRIEVER") or d.retriever,
        policy_dir=Path(env("POLICY_DIR") or d.policy_dir),
        gap_db=Path(env("GAP_DB") or d.gap_db),
        gap_retention_days=int(env("GAP_RETENTION_DAYS") or d.gap_retention_days),
        hr_admin_token=env("HR_ADMIN_TOKEN") or "",
        hr_contact=env("HR_CONTACT") or d.hr_contact,
        rate_limit_per_minute=int(env("RATE_LIMIT_PER_MINUTE") or d.rate_limit_per_minute),
    )
