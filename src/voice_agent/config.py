import logging
import os
from dataclasses import dataclass

from dotenv import load_dotenv

load_dotenv()  # reads .env from the project root into environment variables


@dataclass(frozen=True)
class Settings:
    gemini_api_key: str
    host: str
    port: int
    model: str
    log_level: str


def load_settings() -> Settings:
    return Settings(
        gemini_api_key=os.getenv("GEMINI_API_KEY", ""),
        host=os.getenv("VOICE_HOST", "localhost"),
        port=int(os.getenv("VOICE_PORT", "8765")),
        model=os.getenv("GEMINI_MODEL", "gemini-4-live"),
        log_level=os.getenv("LOG_LEVEL", "INFO"),
    )


def setup_logging(level: str = "INFO") -> None:
    logging.basicConfig(
        level=level.upper(),
        format="%(asctime)s %(levelname)-7s %(name)s: %(message)s",
    )