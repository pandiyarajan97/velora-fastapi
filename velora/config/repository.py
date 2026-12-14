"""Environment (.env via python-dotenv) & Configuration Repository."""

from __future__ import annotations

import importlib.util
import os
from pathlib import Path
from typing import Any

from dotenv import load_dotenv

_MISSING = object()


class EnvLoader:
    @staticmethod
    def load(env_path: str | Path, override: bool = False) -> None:
        p = Path(env_path)
        if p.exists():
            load_dotenv(dotenv_path=p, override=override)


def env(key: str, default: Any = None) -> Any:
    val = os.environ.get(key)
    if val is None:
        return default() if callable(default) else default
    low = val.lower()
    if low in ("true", "(true)"):
        return True
    if low in ("false", "(false)"):
        return False
    if low in ("null", "(null)", "none"):
        return None
    if low in ("empty", "(empty)"):
        return ""
    return val


class ConfigRepository:
    def __init__(self, items: dict[str, Any] | None = None) -> None:
        self.items: dict[str, Any] = dict(items or {})

    def has(self, key: str) -> bool:
        return self.get(key, _MISSING) is not _MISSING

    def get(self, key: str | None = None, default: Any = None) -> Any:
        if key is None:
            return self.items
        if key in self.items:
            return self.items[key]
        curr: Any = self.items
        for seg in str(key).split("."):
            if isinstance(curr, dict) and seg in curr:
                curr = curr[seg]
            else:
                return default() if callable(default) else default
        return curr

    def set(self, key: str | dict[str, Any], value: Any = None) -> ConfigRepository:
        if isinstance(key, dict):
            for k, v in key.items():
                self.set(k, v)
            return self
        segs = str(key).split(".")
        curr = self.items
        for s in segs[:-1]:
            if s not in curr or not isinstance(curr[s], dict):
                curr[s] = {}
            curr = curr[s]
        curr[segs[-1]] = value
        return self

    def all(self) -> dict[str, Any]:
        return dict(self.items)

    def load_directory(self, config_dir: str | Path) -> ConfigRepository:
        d = Path(config_dir)
        if not d.exists():
            return self
        for fp in sorted(d.glob("*.py")):
            if fp.name.startswith("__"):
                continue
            spec = importlib.util.spec_from_file_location(f"velora_fa_cfg_{fp.stem}", fp)
            if spec and spec.loader:
                mod = importlib.util.module_from_spec(spec)
                spec.loader.exec_module(mod)
                self.items[fp.stem] = getattr(mod, "config", getattr(mod, "default", {}))
        return self
