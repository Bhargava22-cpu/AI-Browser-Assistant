"""Application settings; paths are independent of the working directory."""
import os
from dataclasses import dataclass
from pathlib import Path

from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parents[2]
load_dotenv(ROOT / ".env")


@dataclass(frozen=True)
class Settings:
    database_path: Path = Path(os.getenv("AGENT_DB_PATH", ROOT / "data/agent.db")).resolve()
    credentials_dir: Path = Path(os.getenv("GOOGLE_CREDENTIALS_DIR", ROOT / "data/credentials")).resolve()
    screenshots_dir: Path = ROOT / "data/screenshots"
    model: str = os.getenv("GEMINI_MODEL", "gemini-3.5-flash-lite")
    timezone: str = os.getenv("AGENT_TIMEZONE", "Asia/Kolkata")
    headless: bool = os.getenv("PLAYWRIGHT_HEADLESS", "false").lower() == "true"
    max_graph_steps: int = 40
    mode: str = os.getenv("AGENT_MODE", "local")
    browser_action_timeout: int = 120
    public_base_url: str = os.getenv("PUBLIC_BASE_URL", "").rstrip("/")


settings = Settings()
