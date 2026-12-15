"""Configuration from environment variables (and an optional .env). No secrets in code."""

from __future__ import annotations

import os
import subprocess
from functools import lru_cache
from pathlib import Path

from pydantic import SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict

ROOT = Path(__file__).resolve().parents[2]


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=ROOT / ".env", extra="ignore")

    database_url: str = "postgresql://claimlens@localhost:5433/claimlens"
    llm_provider: str = "ollama"  # gemini | ollama | none
    gemini_api_key: SecretStr | None = None
    gemini_model: str = "gemini-flash-latest"
    ollama_url: str = "http://localhost:11434"
    ollama_model: str = "qwen3:4b"
    llm_timeout_s: float = 120.0
    log_level: str = "INFO"
    policy_path: Path = ROOT / "policy" / "rules.yaml"
    data_dir: Path = ROOT / "data"
    git_sha: str | None = None  # set in Docker builds where .git is absent


@lru_cache
def get_settings() -> Settings:
    return Settings()


@lru_cache
def git_sha() -> str:
    s = get_settings()
    if s.git_sha and s.git_sha != "unknown":  # the Docker image defaults GIT_SHA to "unknown"
        return s.git_sha
    if os.environ.get("RENDER_GIT_COMMIT"):  # set by Render at build/run time
        return os.environ["RENDER_GIT_COMMIT"]
    try:
        return subprocess.check_output(
            ["git", "rev-parse", "HEAD"], cwd=ROOT, text=True, stderr=subprocess.DEVNULL
        ).strip()
    except (OSError, subprocess.CalledProcessError):
        return "unknown"
