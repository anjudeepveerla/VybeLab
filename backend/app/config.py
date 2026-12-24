"""Settings, read from environment variables (and a .env file at the repo root or in backend/)."""
from functools import lru_cache
from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict

BACKEND = Path(__file__).resolve().parent.parent
ROOT = BACKEND.parent
DATA = ROOT / "data"
ASSIGNMENTS_FILE = ROOT / "assignments.json"
FRONTEND_DIST = ROOT / "frontend" / "dist"
BUNDLED_WORKSHEETS = ROOT / "frontend" / "public" / "worksheets"


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=(ROOT / ".env", BACKEND / ".env"), extra="ignore")

    env: str = "development"                      # ENV=production on a server
    database_url: str = ""                        # default: SQLite file in data/
    db_pool_size: int = 10
    vybelab_admin_username: str = "vadmb"
    vybelab_admin_password: str = ""              # required in production
    session_days: int = 14
    cookie_secure: bool | None = None             # default: on in production
    public_url: str = ""                          # e.g. https://lab.vybeschool.com, used for the Origin check
    app_timezone: str = "Asia/Kolkata"            # week start and daily charts
    leaderboard_cache_seconds: int = 45

    @property
    def production(self) -> bool:
        return self.env.lower() == "production"

    @property
    def db_url(self) -> str:
        if self.database_url:
            return self.database_url
        DATA.mkdir(parents=True, exist_ok=True)
        return "sqlite:///" + (DATA / "vybelab.db").as_posix()

    @property
    def secure_cookie(self) -> bool:
        return self.production if self.cookie_secure is None else self.cookie_secure

    def check(self) -> None:
        """Refuse to start with an unsafe production setup."""
        if self.production and not self.vybelab_admin_password:
            raise SystemExit("VYBELAB_ADMIN_PASSWORD must be set when ENV=production.")
        if self.production and len(self.vybelab_admin_password) < 12:
            raise SystemExit("VYBELAB_ADMIN_PASSWORD must be at least 12 characters in production.")


@lru_cache
def settings() -> Settings:
    return Settings()
