"""Configuration management module."""

import json
import os
from typing import Any, Dict, Optional


class Config:
    """Application configuration with environment override support.

    Environment overrides follow a two-tier scheme:
    1. Documented legacy keys (AO_API_URL, AO_API_KEY) map directly to config paths.
    2. The scoped prefix AO_CONFIG_ allows arbitrary config-tree overrides:
       AO_CONFIG_DATABASE_HOST=db.example.com → config["database"]["host"]
    Runtime-only values (AO_AGENT_ID, AO_WORKFLOW_ID, etc.) are never imported.
    """

    # Documented override keys that map environment variables to config paths.
    _LEGACY_ENV_OVERRIDES: Dict[str, str] = {
        "AO_API_URL": "api.url",
        "AO_API_KEY": "api.key",
    }

    # Scoped prefix for explicit config-tree overrides.
    # AO_CONFIG_LOG_LEVEL → config["log"]["level"]
    _SCOPED_ENV_PREFIX: str = "AO_CONFIG_"

    def __init__(self, config_path: Optional[str] = None):
        self._data: Dict[str, Any] = {}
        if config_path:
            self.load(config_path)
        self._load_env_overrides()

    def load(self, path: str) -> None:
        with open(path) as f:
            self._data = json.load(f)

    def _load_env_overrides(self) -> None:
        # 1. Import only documented legacy override keys.
        for env_key, config_path in self._LEGACY_ENV_OVERRIDES.items():
            value = os.getenv(env_key)
            if value is not None:
                self._set_nested(config_path, value)

        # 2. Import explicit AO_CONFIG_* scoped overrides.
        prefix = self._SCOPED_ENV_PREFIX
        for key, value in os.environ.items():
            if key.startswith(prefix):
                config_key = key[len(prefix):].lower().replace("_", ".")
                if not config_key:
                    continue
                self._set_nested(config_key, value)

    def _set_nested(self, key: str, value: Any) -> None:
        parts = key.split(".")
        current = self._data
        for part in parts[:-1]:
            if part not in current:
                current[part] = {}
            current = current[part]
        current[parts[-1]] = value

    def get(self, key: str, default: Any = None) -> Any:
        parts = key.split(".")
        current: Any = self._data
        for part in parts:
            if isinstance(current, dict):
                current = current.get(part)
                if current is None:
                    return default
            else:
                return default
        return current

    def set(self, key: str, value: Any) -> None:
        self._set_nested(key, value)

    def to_dict(self) -> Dict:
        return self._data
