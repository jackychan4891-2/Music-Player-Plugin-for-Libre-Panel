"""The plugin's own settings, kept in Libre Panel's private folder (never in config.toml,
which backups copy around).

  <settings>/private/music_player.toml
      sp_dc         = "..."   # Spotify's desktop cookie: Canvas + the account token
      client_id     = "..."   # a Personal-tier app's keys: track lookup on the Web API
      client_secret = "..."
"""

from __future__ import annotations

import os
from pathlib import Path

KEYS = ("sp_dc", "client_id", "client_secret", "canvas", "lyrics")


def settings_dir() -> Path:
    try:
        from libre_panel.config import config_dir

        return Path(config_dir())
    except Exception:
        base = os.environ.get("APPDATA") or os.path.expanduser("~/.config")
        return Path(base) / "LibrePanel"


def secrets_file() -> Path:
    return settings_dir() / "private" / "music_player.toml"


def read_secrets() -> dict[str, str]:
    """The private file's plain key = "value" lines; {} when there is none."""
    path = secrets_file()
    try:
        import tomllib

        with open(path, "rb") as handle:
            data = tomllib.load(handle)
    except Exception:
        return {}
    return {key: str(value) for key, value in data.items() if isinstance(value, str) and value}
