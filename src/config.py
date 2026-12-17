"""Local configuration without provider selection or credential output."""

import os
from dataclasses import dataclass, field
from pathlib import Path

from dotenv import dotenv_values

PROJECT_ROOT = Path(__file__).resolve().parents[1]
LOG_LEVELS = {"DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL"}


class ConfigurationError(ValueError):
    """A configuration error safe to display without its supplied value."""


@dataclass(frozen=True)
class Settings:
    data_dir: Path
    log_level: str
    # 서버를 켤 때만 필요하다. password가 들어 있으므로 repr에서 숨긴다.
    database_url: str | None = field(default=None, repr=False)


def load_settings(env_file: Path | None = None) -> Settings:
    """Read .env without changing os.environ; environment variables take priority."""
    path = env_file if env_file is not None else PROJECT_ROOT / ".env"
    if env_file is not None and not path.is_file():
        raise ConfigurationError("지정한 환경변수 파일이 없습니다.")
    try:
        values = dotenv_values(path, interpolate=False) if path.is_file() else {}
    except (OSError, UnicodeError):
        raise ConfigurationError("환경변수 파일을 읽을 수 없습니다.") from None

    def read(name: str, default: str) -> str:
        value = os.environ.get(name, values.get(name, default))
        if value is None or not value.strip():
            raise ConfigurationError(f"{name} 값이 비어 있습니다.")
        return value.strip()

    level = read("RFP_LOG_LEVEL", "INFO").upper()
    if level not in LOG_LEVELS:
        raise ConfigurationError("RFP_LOG_LEVEL은 DEBUG/INFO/WARNING/ERROR/CRITICAL 중 하나여야 합니다.")
    data_dir = Path(read("RFP_DATA_DIR", "data"))
    if not data_dir.is_absolute():
        data_dir = PROJECT_ROOT / data_dir
    has_database_url = "RFP_DATABASE_URL" in os.environ or "RFP_DATABASE_URL" in values
    database_url = read("RFP_DATABASE_URL", "") if has_database_url else None
    return Settings(data_dir=data_dir, log_level=level, database_url=database_url)
