"""SQLAlchemy 2.0 DatabaseManager supporting engines, sessions, raw SQL, and transactions."""

from __future__ import annotations

import contextlib
import contextvars
from pathlib import Path
from typing import Any, Callable

from sqlalchemy import create_engine, text
from sqlalchemy.engine import Engine
from sqlalchemy.orm import Session, sessionmaker
from sqlalchemy.pool import StaticPool


class DatabaseManager:
    def __init__(self, app: Any) -> None:
        self.app = app
        self.engines: dict[str, Engine] = {}
        self.session_factories: dict[str, sessionmaker[Session]] = {}
        self._session_var: contextvars.ContextVar[Session | None] = contextvars.ContextVar(
            "velora_sa_session", default=None
        )
        self._shared_sessions: dict[str, Session] = {}

    def get_default_connection(self) -> str:
        return str(self.app.make("config").get("database.default", "sqlite"))

    def engine(self, name: str | None = None) -> Engine:
        cname = name or self.get_default_connection()
        if cname in self.engines:
            return self.engines[cname]

        cfg = self.app.make("config").get(f"database.connections.{cname}")
        if not cfg:
            raise RuntimeError(f"Database connection [{cname}] not configured.")

        url = cfg["url"]
        if url.startswith("sqlite:///") and not url.endswith(":memory:"):
            db_file = Path(url.removeprefix("sqlite:///"))
            db_file.parent.mkdir(parents=True, exist_ok=True)

        connect_args = {"check_same_thread": False} if url.startswith("sqlite") else {}
        extra_kwargs: dict[str, Any] = {}
        if url in ("sqlite:///:memory:", "sqlite://"):
            extra_kwargs["poolclass"] = StaticPool
        eng = create_engine(url, echo=bool(cfg.get("echo", False)), connect_args=connect_args, future=True, **extra_kwargs)
        self.engines[cname] = eng
        self.session_factories[cname] = sessionmaker(bind=eng, expire_on_commit=False, future=True)
        return eng

    def session_factory(self, name: str | None = None) -> sessionmaker[Session]:
        cname = name or self.get_default_connection()
        if cname not in self.session_factories:
            self.engine(cname)
        return self.session_factories[cname]

    def session(self, name: str | None = None) -> Session:
        cname = name or self.get_default_connection()
        ctx_sess = self._session_var.get()
        if ctx_sess is not None:
            return ctx_sess
        if cname not in self._shared_sessions:
            self._shared_sessions[cname] = self.session_factory(cname)()
        return self._shared_sessions[cname]

    @contextlib.contextmanager
    def session_scope(self, name: str | None = None):
        sess = self.session_factory(name)()
        token = self._session_var.set(sess)
        try:
            yield sess
            sess.commit()
        except Exception:
            sess.rollback()
            raise
        finally:
            self._session_var.reset(token)
            sess.close()

    def transaction(self, callback: Callable[[Session], Any], name: str | None = None) -> Any:
        sess = self.session(name)
        try:
            res = callback(sess)
            sess.commit()
            return res
        except Exception:
            sess.rollback()
            raise

    def select(self, sql: str, params: dict[str, Any] | None = None, name: str | None = None) -> list[dict[str, Any]]:
        res = self.session(name).execute(text(sql), params or {})
        return [dict(row._mapping) for row in res.fetchall()]

    def execute(self, sql: str, params: dict[str, Any] | None = None, name: str | None = None) -> Any:
        sess = self.session(name)
        res = sess.execute(text(sql), params or {})
        sess.commit()
        return res

    def disconnect(self, name: str | None = None) -> None:
        cname = name or self.get_default_connection()
        sess = self._shared_sessions.pop(cname, None)
        if sess is not None:
            sess.close()
        eng = self.engines.pop(cname, None)
        if eng is not None:
            eng.dispose()
        self.session_factories.pop(cname, None)
