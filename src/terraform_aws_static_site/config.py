"""Configuration from environment variables or a JSON file.

No secrets live here. Anything sensitive (API keys for upstream providers)
is referenced by environment-variable *name* elsewhere, never stored.
"""
from __future__ import annotations
import json, os
from dataclasses import dataclass
from pathlib import Path
from .errors import ConfigError

@dataclass(frozen=True)
class Settings:
    host: str = "127.0.0.1"
    port: int = 8004
    db_path: str = "data/tfstatic-history.db"
    log_level: str = "INFO"
    page_size: int = 20
    max_page_size: int = 100

    def __post_init__(self):
        if not (0 <= self.port <= 65535):
            raise ConfigError(f"port out of range: {self.port}")
        if self.log_level.upper() not in {"DEBUG","INFO","WARNING","ERROR","CRITICAL"}:
            raise ConfigError(f"unknown log level: {self.log_level}")
        if not (1 <= self.page_size <= self.max_page_size <= 1000):
            raise ConfigError("page sizes must satisfy 1 <= page_size <= max_page_size <= 1000")
        if not self.host.strip():
            raise ConfigError("host must not be empty")

    @classmethod
    def from_env(cls, env: dict | None = None) -> "Settings":
        e = os.environ if env is None else env
        def get(key, default):
            return e.get("TFSTATIC_" + key, default)
        try:
            return cls(host=get("HOST", cls.host), port=int(get("PORT", cls.port)),
                       db_path=get("DB_PATH", cls.db_path),
                       log_level=str(get("LOG_LEVEL", cls.log_level)).upper(),
                       page_size=int(get("PAGE_SIZE", cls.page_size)),
                       max_page_size=int(get("MAX_PAGE_SIZE", cls.max_page_size)))
        except ValueError as exc:
            raise ConfigError(f"invalid numeric setting: {exc}") from exc

    @classmethod
    def from_file(cls, path: str | Path) -> "Settings":
        try:
            data = json.loads(Path(path).read_text(encoding="utf-8"))
        except (OSError, ValueError) as exc:
            raise ConfigError(f"cannot read config file {path}: {exc}") from exc
        if not isinstance(data, dict):
            raise ConfigError("config file must contain a JSON object")
        known = {"host","port","db_path","log_level","page_size","max_page_size"}
        unknown = set(data) - known
        if unknown:
            raise ConfigError(f"unknown config keys: {sorted(unknown)}")
        return cls(**data)

    def as_dict(self) -> dict:
        return {"host": self.host, "port": self.port, "db_path": self.db_path,
                 "log_level": self.log_level, "page_size": self.page_size,
                 "max_page_size": self.max_page_size}
