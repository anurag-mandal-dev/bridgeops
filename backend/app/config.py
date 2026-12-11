import os
from pathlib import Path

from dotenv import load_dotenv

load_dotenv(Path(__file__).resolve().parents[2] / ".env")

FRONTEND_ORIGIN = os.getenv("FRONTEND_ORIGIN", "http://localhost:5173")


def get_env(name: str) -> str | None:
    return os.getenv(name)


def get_database_url() -> str:
    return os.getenv("DATABASE_URL", "sqlite:///./bridgeops.db")
