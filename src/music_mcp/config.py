"""Loads config.toml (this computer) and settings.toml (one user)."""

from __future__ import annotations

import getpass
import math
import os
import re
import tomllib
from dataclasses import dataclass
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[2]

DEFAULT_SETTINGS = """\
# Personal preferences. This file moves with the user between computers.

[listening]
skip_below = 0.25         # moved on before 25% = skipped
complete_above = 0.80     # heard 80% or more = completed

[taste]
half_life_days = 30       # after 30 days a play counts half

[playlist]
similarity_weight = 0.5   # similarity to the request
taste_weight = 0.4        # personal preference
freshness_weight = 0.1    # time since last played
max_per_artist = 3
discovery_share = 0.15    # share of rarely played songs
"""

# Names Windows reserves for devices; they cannot be folder names.
_RESERVED = re.compile(r"(con|prn|aux|nul|com\d|lpt\d)", re.IGNORECASE)


class ConfigError(Exception):
    """A configuration problem the user can fix."""


@dataclass(frozen=True)
class Settings:
    skip_below: float = 0.25
    complete_above: float = 0.80
    half_life_days: float = 30
    similarity_weight: float = 0.5
    taste_weight: float = 0.4
    freshness_weight: float = 0.1
    max_per_artist: int = 3
    discovery_share: float = 0.15


_SECTIONS = {
    "listening": ("skip_below", "complete_above"),
    "taste": ("half_life_days",),
    "playlist": (
        "similarity_weight",
        "taste_weight",
        "freshness_weight",
        "max_per_artist",
        "discovery_share",
    ),
}


@dataclass(frozen=True)
class Config:
    user: str
    user_dir: Path
    libraries: dict[str, Path]
    settings: Settings
    ignore_names: tuple[str, ...] = ()
    backup_dir: Path | None = None  # this user's backups; None: no backups
    scan_timeout_seconds: float = 300

    @property
    def db_path(self) -> Path:
        return self.user_dir / "music.db"


def validate_user(name: str) -> str:
    """Return a name that is safe to use as a single folder name."""
    name = name.strip()
    if not re.fullmatch(r"\w[\w \-]{0,63}", name) or _RESERVED.fullmatch(name):
        raise ConfigError(
            f"Invalid user name {name!r}: use letters, digits, spaces, '-' and '_' only."
        )
    return name


def default_user() -> str:
    """The operating system's user name, with unsupported characters replaced."""
    return re.sub(r"[^\w \-]", "_", getpass.getuser())


def _read_toml(path: Path) -> dict:
    try:
        # utf-8-sig: some Windows editors add a byte order mark.
        return tomllib.loads(path.read_text(encoding="utf-8-sig"))
    except FileNotFoundError:
        raise ConfigError(f"Missing file: {path}") from None
    except (tomllib.TOMLDecodeError, UnicodeDecodeError) as exc:
        raise ConfigError(f"Cannot read {path}: {exc}") from None


def _resolve(raw: object, base: Path, key: str) -> Path:
    if not isinstance(raw, str) or not raw.strip():
        raise ConfigError(f"config.toml: {key} must be a path in quotes.")
    return (base / Path(os.path.expandvars(raw)).expanduser()).resolve()


def _load_settings(path: Path) -> Settings:
    raw = _read_toml(path)
    values = {}
    for section, keys in _SECTIONS.items():
        table = raw.get(section, {})
        if not isinstance(table, dict):
            raise ConfigError(f"{path.name}: [{section}] must be a section.")
        for key in keys:
            if key in table:
                value = table[key]
                if isinstance(value, bool) or not isinstance(value, (int, float)):
                    raise ConfigError(f"{path.name}: {key} must be a number.")
                values[key] = value
    s = Settings(**values)

    if not 0 <= s.skip_below <= s.complete_above <= 1:
        raise ConfigError(
            f"{path.name}: skip_below and complete_above must be between 0 and 1, in that order."
        )
    if s.half_life_days <= 0:
        raise ConfigError(f"{path.name}: half_life_days must be above 0.")
    weights = (s.similarity_weight, s.taste_weight, s.freshness_weight)
    if min(weights) < 0 or s.taste_weight + s.freshness_weight <= 0:
        raise ConfigError(
            f"{path.name}: weights cannot be negative, and taste and freshness cannot both be 0."
        )
    if not isinstance(s.max_per_artist, int) or s.max_per_artist < 1:
        raise ConfigError(f"{path.name}: max_per_artist must be a whole number, 1 or more.")
    if not 0 <= s.discovery_share <= 1:
        raise ConfigError(f"{path.name}: discovery_share must be between 0 and 1.")
    return s


def load_config(user: str | None = None, config_path: Path | None = None) -> Config:
    """Load the configuration and create the user's folder on first use."""
    path = (config_path or PROJECT_ROOT / "config.toml").resolve()
    raw = _read_toml(path)
    name = validate_user(user if user is not None else default_user())

    libraries = raw.get("libraries")
    if not isinstance(libraries, dict) or not libraries:
        raise ConfigError("config.toml: add at least one music folder under [libraries].")
    ignore_names = raw.get("ignore_names", [])
    if not isinstance(ignore_names, list) or not all(isinstance(n, str) for n in ignore_names):
        raise ConfigError("config.toml: ignore_names must be a list of names in quotes.")

    timeout = raw.get("scan_timeout_seconds", Config.scan_timeout_seconds)
    is_number = isinstance(timeout, (int, float)) and not isinstance(timeout, bool)
    if not is_number or not 0 < timeout < math.inf:
        raise ConfigError("config.toml: scan_timeout_seconds must be a number above 0.")

    backup_dir = None
    if "backup_dir" in raw:
        backup_dir = _resolve(raw["backup_dir"], path.parent, "backup_dir") / name

    user_dir = _resolve(raw.get("data_dir", "data"), path.parent, "data_dir") / "users" / name
    user_dir.mkdir(parents=True, exist_ok=True)
    settings_path = user_dir / "settings.toml"
    if not settings_path.exists():
        settings_path.write_text(DEFAULT_SETTINGS, encoding="utf-8")

    return Config(
        user=name,
        user_dir=user_dir,
        libraries={k: _resolve(v, path.parent, f"libraries.{k}") for k, v in libraries.items()},
        settings=_load_settings(settings_path),
        ignore_names=tuple(ignore_names),
        backup_dir=backup_dir,
        scan_timeout_seconds=timeout,
    )
