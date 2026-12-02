"""Runtime configuration.

Secrets come from the environment only. Nothing in this repo should ever
contain a REDCap token, and the portal database must never contain PHI --
see docs/DEIDENTIFICATION.md for the field-level contract.
"""
from functools import lru_cache
from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict

REPO_ROOT = Path(__file__).resolve().parents[2]


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=str(REPO_ROOT / ".env"), env_file_encoding="utf-8", extra="ignore"
    )

    # --- portal database (de-identified data only) ---
    # Forward slashes on every OS: a Windows path's backslashes are not valid
    # in a URL, and SQLAlchemy accepts "sqlite:///C:/..." on Windows.
    database_url: str = f"sqlite:///{(REPO_ROOT / 'data' / 'portal.db').as_posix()}"

    # --- REDCap source (ETL only; never read by the web API) ---
    redcap_api_url: str = "https://redcap.partners.org/redcap/api/"
    redcap_api_token: str = ""

    # Which project mapping this instance serves. Lets a second instance run
    # the same code against a different registry -- see scripts/run-plga.ps1.
    project_mapping: str = ""

    # --- de-identification ---
    # Protocol number prefixed to every published subject id, so an id is
    # self-describing outside the portal: "10-417-1001", not a bare "1001".
    # Applied idempotently -- if REDCap record ids already carry it, it is
    # not doubled. Set to "" to publish record ids exactly as stored.
    study_prefix: str = "10-417"
    # HIPAA Safe Harbor: ages over 89 are aggregated into a single 90+ bucket.
    age_cap: int = 89

    # --- disclosure control ---
    # Aggregate buckets with fewer than this many subjects are suppressed
    # rather than reported, so rare combinations can't be narrowed to a person.
    min_cell_size: int = 5
    suppression_enabled: bool = True

    # --- auth ---
    session_secret: str = "dev-only-insecure-secret-change-me"
    session_ttl_hours: int = 12
    api_key_prefix: str = "ctp"

    # --- app ---
    cors_origins: str = "http://localhost:5180"
    app_name: str = "10-417 Portal"

    @property
    def cors_origin_list(self) -> list[str]:
        return [o.strip() for o in self.cors_origins.split(",") if o.strip()]


    def resolved_database_url(self) -> str:
        """Make a relative sqlite path mean the same thing from any directory.

        `sqlite:///./data/portal.db` in .env would otherwise resolve against
        the working directory, so running the loader from backend/ would
        quietly create a second database.
        """
        prefix = "sqlite:///"
        if not self.database_url.startswith(prefix):
            return self.database_url
        raw = self.database_url[len(prefix):]
        # is_absolute() rather than startswith("/"): on Windows an absolute
        # path is "C:/...", which the old check mistook for a relative one.
        if Path(raw).is_absolute():
            return self.database_url
        return f"{prefix}{(REPO_ROOT / raw).resolve().as_posix()}"


@lru_cache
def get_settings() -> Settings:
    return Settings()


settings = get_settings()
