"""Logging (Console/Single/Daily/Null) and Translator (i18n)."""

from __future__ import annotations

import json
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

LEVELS = {"emergency": 0, "alert": 1, "critical": 2, "error": 3, "warning": 4, "notice": 5, "info": 6, "debug": 7}


class Logger:
    def __init__(self, driver: Any, level: str = "debug") -> None:
        self.driver = driver
        self.level = level
        self.shared_context: dict[str, Any] = {}

    def with_context(self, ctx: dict[str, Any]) -> Logger:
        self.shared_context.update(ctx)
        return self

    def log(self, level: str, message: Any, context: dict[str, Any] | None = None) -> None:
        if LEVELS.get(level, 6) > LEVELS.get(self.level, 7):
            return
        entry = {
            "timestamp": datetime.now(timezone.utc).isoformat(),
            "level": level.upper(),
            "message": message if isinstance(message, str) else json.dumps(message),
            "context": {**self.shared_context, **(context or {})},
        }
        self.driver.write(entry)

    def error(self, msg: Any, ctx: dict[str, Any] | None = None) -> None: self.log("error", msg, ctx)
    def warning(self, msg: Any, ctx: dict[str, Any] | None = None) -> None: self.log("warning", msg, ctx)
    def info(self, msg: Any, ctx: dict[str, Any] | None = None) -> None: self.log("info", msg, ctx)
    def debug(self, msg: Any, ctx: dict[str, Any] | None = None) -> None: self.log("debug", msg, ctx)


class _ConsoleDriver:
    def write(self, e: dict[str, Any]) -> None:
        ctx = f" {json.dumps(e['context'])}" if e["context"] else ""
        stream = sys.stderr if e["level"] in ("ERROR", "WARNING", "CRITICAL") else sys.stdout
        print(f"[{e['timestamp']}] {e['level']}: {e['message']}{ctx}", file=stream)


class _FileDriver:
    def __init__(self, fp: Path, daily: bool = False) -> None:
        self.fp = fp
        self.daily = daily

    def write(self, e: dict[str, Any]) -> None:
        target = self.fp.with_name(f"{self.fp.stem}-{datetime.now(timezone.utc).strftime('%Y-%m-%d')}{self.fp.suffix or '.log'}") if self.daily else self.fp
        target.parent.mkdir(parents=True, exist_ok=True)
        ctx = f" {json.dumps(e['context'])}" if e["context"] else ""
        with target.open("a", encoding="utf-8") as fh:
            fh.write(f"[{e['timestamp']}] {e['level']}: {e['message']}{ctx}\n")


class _NullDriver:
    def write(self, e: dict[str, Any]) -> None: pass


class LogManager:
    def __init__(self, app: Any) -> None:
        self.app = app
        self.channels: dict[str, Logger] = {}

    def channel(self, name: str | None = None) -> Logger:
        cfg = self.app.make("config")
        cname = name or cfg.get("logging.default", "console")
        if cname in self.channels:
            return self.channels[cname]
        ccfg = cfg.get(f"logging.channels.{cname}", {"driver": "console", "level": "debug"})
        drv = ccfg.get("driver", "console")
        lvl = ccfg.get("level", "debug")
        if drv == "single":
            logger = Logger(_FileDriver(Path(ccfg.get("path", self.app.storage_path("logs/velora.log"))), False), lvl)
        elif drv == "daily":
            logger = Logger(_FileDriver(Path(ccfg.get("path", self.app.storage_path("logs/velora.log"))), True), lvl)
        elif drv == "null":
            logger = Logger(_NullDriver(), lvl)
        else:
            logger = Logger(_ConsoleDriver(), lvl)
        self.channels[cname] = logger
        return logger

    def with_context(self, ctx: dict[str, Any]) -> Logger: return self.channel().with_context(ctx)
    def error(self, msg: Any, ctx: dict[str, Any] | None = None) -> None: self.channel().error(msg, ctx)
    def warning(self, msg: Any, ctx: dict[str, Any] | None = None) -> None: self.channel().warning(msg, ctx)
    def info(self, msg: Any, ctx: dict[str, Any] | None = None) -> None: self.channel().info(msg, ctx)
    def debug(self, msg: Any, ctx: dict[str, Any] | None = None) -> None: self.channel().debug(msg, ctx)


class Translator:
    def __init__(self, lang_path: str | Path, locale: str = "en", fallback: str = "en") -> None:
        self.lang_path = Path(lang_path)
        self.locale = locale
        self.fallback = fallback
        self.cache: dict[str, dict[str, Any]] = {}

    def _load(self, loc: str) -> dict[str, Any]:
        if loc in self.cache:
            return self.cache[loc]
        fp = self.lang_path / f"{loc}.json"
        data = json.loads(fp.read_text(encoding="utf-8")) if fp.exists() else {}
        self.cache[loc] = data
        return data

    def get(self, key: str, replace: dict[str, Any] | None = None, locale: str | None = None) -> str:
        from ..support.utils import Arr
        loc = locale or self.locale
        line = Arr.get(self._load(loc), key, None)
        if line is None and self.fallback != loc:
            line = Arr.get(self._load(self.fallback), key, None)
        out = str(key if line is None else line)
        for k, v in (replace or {}).items():
            out = out.replace(f":{k}", str(v))
        return out
