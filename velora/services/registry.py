"""Enterprise Services: Cache, Events, Broadcast, Queue/Bus, Mail, Notifications, Storage, Schedule."""

from __future__ import annotations

import hashlib
import json
import re
import shutil
import smtplib
import time
import uuid
from datetime import datetime, timezone
from email.message import EmailMessage
from pathlib import Path
from typing import Any, Callable

from ..support.utils import Str

_MISSING = object()


class _MemoryCache:
    def __init__(self) -> None:
        self.store: dict[str, tuple[Any, float | None]] = {}
        self.locks: dict[str, float] = {}

    def get(self, key: str) -> Any:
        entry = self.store.get(key)
        if not entry:
            return _MISSING
        val, exp = entry
        if exp is not None and time.time() > exp:
            self.store.pop(key, None)
            return _MISSING
        return val

    def put(self, key: str, value: Any, ttl: float | None = None) -> bool:
        self.store[key] = (value, None if ttl is None else time.time() + ttl)
        return True

    def forget(self, key: str) -> bool: return self.store.pop(key, None) is not None
    def flush(self) -> bool: self.store.clear(); return True

    def acquire_lock(self, name: str, secs: int = 10) -> bool:
        exp = self.locks.get(name)
        if exp and time.time() < exp:
            return False
        self.locks[name] = time.time() + secs
        return True

    def release_lock(self, name: str) -> None: self.locks.pop(name, None)


class CacheManager:
    def __init__(self, app: Any) -> None:
        self.app = app
        self._mem = _MemoryCache()

    def get(self, key: str, default: Any = None) -> Any:
        v = self._mem.get(key)
        return (default() if callable(default) else default) if v is _MISSING else v

    def has(self, key: str) -> bool: return self._mem.get(key) is not _MISSING
    def put(self, key: str, value: Any, ttl_seconds: float | None = None) -> bool: return self._mem.put(key, value, ttl_seconds)
    def forget(self, key: str) -> bool: return self._mem.forget(key)
    def flush(self) -> bool: return self._mem.flush()

    def remember(self, key: str, ttl_seconds: float | None, cb: Callable[[], Any]) -> Any:
        v = self._mem.get(key)
        if v is not _MISSING:
            return v
        val = cb()
        self._mem.put(key, val, ttl_seconds)
        return val

    def increment(self, key: str, amt: int = 1) -> int:
        nxt = int(self.get(key, 0) or 0) + amt
        self.put(key, nxt)
        return nxt

    def lock(self, name: str, seconds: int = 10) -> Any:
        mem = self._mem
        return type("Lock", (), {
            "acquire": staticmethod(lambda: mem.acquire_lock(name, seconds)),
            "release": staticmethod(lambda: mem.release_lock(name)),
            "block": staticmethod(lambda _t, fn: (fn() if mem.acquire_lock(name, seconds) else (_ for _ in ()).throw(RuntimeError(f"Lock [{name}] busy")))),
        })()


class EventDispatcher:
    def __init__(self, app: Any) -> None:
        self.app = app
        self.listeners: dict[str, list[Any]] = {}
        self.wildcards: list[tuple[str, Any]] = []
        self._faking = False
        self._dispatched: list[dict[str, Any]] = []

    def listen(self, event: str | type, listener: Any) -> EventDispatcher:
        name = event if isinstance(event, str) else event.__name__
        if "*" in name:
            self.wildcards.append((name, listener))
        else:
            self.listeners.setdefault(name, []).append(listener)
        return self

    def dispatch(self, event: Any, payload: Any = None) -> None:
        name = event if isinstance(event, str) else event.__class__.__name__
        data = payload if isinstance(event, str) else event
        if self._faking:
            self._dispatched.append({"name": name, "event": data})
            return
        for lst in self.listeners.get(name, []):
            lst(data, name)
        for pat, lst in self.wildcards:
            if Str.is_match(pat, name):
                lst(data, name)

    def fake(self) -> EventDispatcher: self._faking = True; self._dispatched = []; return self
    def assert_dispatched(self, name: str) -> None:
        if not any(d["name"] == name for d in self._dispatched):
            raise AssertionError(f"Event [{name}] not dispatched.")


class BroadcastManager:
    def __init__(self, app: Any) -> None:
        self.app = app
        self.channels: list[tuple[str, Callable[..., bool]]] = []

    def channel(self, pattern: str, cb: Callable[..., bool]) -> BroadcastManager:
        self.channels.append((pattern, cb))
        return self

    def authorize(self, ch: str, user: Any) -> bool:
        for pat, cb in self.channels:
            regex = "^" + re.sub(r"\\\{[a-zA-Z0-9_]+\\\}", r"([^.]+)", re.escape(pat)) + "$"
            m = re.match(regex, ch)
            if m:
                return bool(cb(user, *m.groups()))
        return False


class Job:
    tries: int = 3
    queue: str = "default"

    def __init__(self, **payload: Any) -> None:
        for k, v in payload.items():
            setattr(self, k, v)

    @classmethod
    def dispatch(cls, **payload: Any) -> Any:
        from ..support.utils import app
        return app("queue").push(cls(**payload))

    def handle(self, app: Any = None) -> Any: pass
    def failed(self, err: Exception) -> None: pass


class QueueManager:
    def __init__(self, app: Any) -> None:
        self.app = app
        self.queues: dict[str, list[dict[str, Any]]] = {}
        self._faking = False
        self._pushed: list[Any] = []

    def push(self, job: Any, queue: str = "default") -> str:
        if self._faking:
            self._pushed.append(job)
            return "fake-job"
        jid = str(uuid.uuid4())
        self.queues.setdefault(queue, []).append({"id": jid, "job": job, "attempts": 0})
        return jid

    def process_next(self, queue: str = "default") -> bool:
        lst = self.queues.get(queue, [])
        if not lst:
            return False
        item = lst.pop(0)
        job = item["job"]
        try:
            job(self.app) if callable(job) and not hasattr(job, "handle") else job.handle(self.app)
            return True
        except Exception as err:
            item["attempts"] += 1
            if item["attempts"] < getattr(job.__class__, "tries", 3):
                lst.append(item)
            elif hasattr(job, "failed"):
                job.failed(err)
            return False

    def drain(self, queue: str = "default") -> int:
        cnt = 0
        while self.process_next(queue):
            cnt += 1
        return cnt

    def fake(self) -> QueueManager: self._faking = True; self._pushed = []; return self
    def assert_pushed(self, job_cls: type) -> None:
        if not any(isinstance(j, job_cls) for j in self._pushed):
            raise AssertionError(f"Job [{job_cls.__name__}] not pushed.")


class BusDispatcher:
    def __init__(self, app: Any) -> None:
        self.app = app

    def dispatch(self, job: Any) -> Any: return self.app.make("queue").push(job)

    def chain(self, jobs: list[Any]) -> Any:
        app = self.app
        return type("Chain", (), {"dispatch": staticmethod(lambda: [j(app) if callable(j) and not hasattr(j, "handle") else j.handle(app) for j in jobs])})()


class Mailable:
    def __init__(self) -> None:
        self._to: list[str] = []
        self._subject = ""
        self._html = ""

    def to(self, addr: str | list[str]) -> Mailable: self._to.extend(addr if isinstance(addr, list) else [addr]); return self
    def subject(self, s: str) -> Mailable: self._subject = s; return self
    def html(self, h: str) -> Mailable: self._html = h; return self
    def build(self) -> Any: pass


class Mailer:
    def __init__(self, app: Any) -> None:
        self.app = app
        self._faking = False
        self._sent: list[Mailable] = []

    def to(self, addr: str | list[str]) -> Any:
        mailer = self
        return type("Pending", (), {"send": staticmethod(lambda m: mailer.send(m.to(addr)))})()

    def send(self, mailable: Mailable) -> Mailable:
        mailable.build()
        if self._faking:
            self._sent.append(mailable)
            return mailable
        if self.app.bound("log"):
            self.app.make("log").info(f"[MAIL] To: {', '.join(mailable._to)} | Subject: {mailable._subject}")
        return mailable

    def fake(self) -> Mailer: self._faking = True; self._sent = []; return self
    def assert_sent(self, cls: type) -> None:
        if not any(isinstance(m, cls) for m in self._sent):
            raise AssertionError(f"Mailable [{cls.__name__}] not sent.")


class NotificationBase:
    def via(self, notifiable: Any) -> list[str]: return ["database"]
    def to_mail(self, notifiable: Any) -> Mailable | None: return None
    def to_database(self, notifiable: Any) -> dict[str, Any]: return {}


class NotificationManager:
    def __init__(self, app: Any) -> None:
        self.app = app
        self._faking = False
        self._sent: list[tuple[Any, NotificationBase]] = []

    def send(self, target: Any, notif: NotificationBase) -> None:
        if self._faking:
            self._sent.append((target, notif))

    def fake(self) -> NotificationManager: self._faking = True; self._sent = []; return self
    def assert_sent_to(self, target: Any, cls: type) -> None:
        if not any(t is target and isinstance(n, cls) for t, n in self._sent):
            raise AssertionError(f"Notification [{cls.__name__}] not sent.")


class _Disk:
    def __init__(self, root: Path | None = None, memory: bool = False) -> None:
        self.root = root
        self.memory = memory
        self._mem: dict[str, bytes] = {}
        if root:
            root.mkdir(parents=True, exist_ok=True)

    def put(self, file_path: str, contents: str | bytes) -> bool:
        buf = contents if isinstance(contents, bytes) else str(contents).encode("utf-8")
        if self.memory or self.root is None:
            self._mem[file_path.lstrip("/")] = buf
            return True
        target = (self.root / file_path.lstrip("/")).resolve()
        if not str(target).startswith(str(self.root.resolve())):
            raise PermissionError("Path traversal blocked.")
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(buf)
        return True

    def get(self, file_path: str) -> str:
        if self.memory or self.root is None:
            return self._mem[file_path.lstrip("/")].decode("utf-8")
        return (self.root / file_path.lstrip("/")).read_text(encoding="utf-8")

    def exists(self, file_path: str) -> bool:
        if self.memory or self.root is None:
            return file_path.lstrip("/") in self._mem
        return (self.root / file_path.lstrip("/")).exists()


class FilesystemManager:
    def __init__(self, app: Any) -> None:
        self.app = app
        self.disks: dict[str, _Disk] = {}

    def disk(self, name: str | None = None) -> _Disk:
        dname = name or self.app.make("config").get("filesystems.default", "local")
        if dname not in self.disks:
            if dname == "memory":
                self.disks[dname] = _Disk(memory=True)
            else:
                self.disks[dname] = _Disk(self.app.storage_path("app"))
        return self.disks[dname]

    def fake(self, name: str = "local") -> _Disk:
        self.disks[name] = _Disk(memory=True)
        return self.disks[name]

    def put(self, p: str, c: str | bytes) -> bool: return self.disk().put(p, c)
    def get(self, p: str) -> str: return self.disk().get(p)
    def exists(self, p: str) -> bool: return self.disk().exists(p)


class Schedule:
    def __init__(self, app: Any) -> None:
        self.app = app
        self.events: list[dict[str, Any]] = []

    def call(self, fn: Callable[[Any], Any], desc: str = "Task") -> Any:
        ev = {"fn": fn, "desc": desc, "expr": "* * * * *"}
        self.events.append(ev)
        return type("SchedEv", (), {
            "every_minute": lambda _s: ev.__setitem__("expr", "* * * * *") or _s,
            "daily_at": lambda _s, t: ev.__setitem__("expr", f"{t.split(':')[1]} {t.split(':')[0]} * * *") or _s,
        })()

    def run_due(self) -> list[str]:
        ran = []
        for ev in self.events:
            ev["fn"](self.app)
            ran.append(ev["desc"])
        return ran
