"""Support utilities: Str, Arr, Collection, Facades, and Helpers."""

from __future__ import annotations

import random
import re
import uuid
from typing import Any, Callable, Iterable

from ..container.container import Container


class Str:
    @staticmethod
    def studly(value: str) -> str:
        return "".join(p[:1].upper() + p[1:] for p in re.split(r"[-_\s]+", str(value)) if p)

    @staticmethod
    def snake(value: str, delimiter: str = "_") -> str:
        s = re.sub(r"([a-z\d])([A-Z])", rf"\1{delimiter}\2", str(value))
        return re.sub(r"[-\s]+", delimiter, s).lower()

    @staticmethod
    def kebab(value: str) -> str:
        return Str.snake(value, "-")

    @staticmethod
    def slug(title: str, separator: str = "-") -> str:
        s = re.sub(r"[^a-z0-9\s-]", "", str(title).lower())
        return re.sub(r"[\s_-]+", separator, s.strip()).strip(separator)

    @staticmethod
    def uuid() -> str:
        return str(uuid.uuid4())

    @staticmethod
    def random(length: int = 16) -> str:
        chars = "ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789"
        return "".join(random.SystemRandom().choice(chars) for _ in range(length))

    @staticmethod
    def is_match(pattern: str | list[str], value: str) -> bool:
        patterns = pattern if isinstance(pattern, list) else [pattern]
        return any(bool(re.match("^" + re.escape(p).replace(r"\*", ".*") + "$", str(value), re.DOTALL)) for p in patterns)

    @staticmethod
    def plural(value: str, count: int = 2) -> str:
        if abs(count) == 1:
            return value
        w = str(value)
        low = w.lower()
        irreg = {"person": "people", "man": "men", "woman": "women", "child": "children", "status": "statuses"}
        if low in irreg:
            return irreg[low].capitalize() if w[:1].isupper() else irreg[low]
        if re.search(r"(s|x|z|ch|sh)$", w, re.I):
            return f"{w}es"
        if re.search(r"[^aeiou]y$", w, re.I):
            return f"{w[:-1]}ies"
        return f"{w}s"

    @staticmethod
    def singular(value: str) -> str:
        w = str(value)
        if re.search(r"ies$", w, re.I):
            return f"{w[:-3]}y"
        if re.search(r"(s|x|z|ch|sh)es$", w, re.I):
            return w[:-2]
        if w.endswith("s") and not w.endswith("ss"):
            return w[:-1]
        return w


_MISSING = object()


class Arr:
    @staticmethod
    def get(target: Any, key: Any, default: Any = None) -> Any:
        if key is None:
            return target
        if isinstance(target, dict) and key in target:
            return target[key]
        curr = target
        for seg in str(key).split("."):
            if isinstance(curr, dict) and seg in curr:
                curr = curr[seg]
            elif isinstance(curr, list) and seg.isdigit() and 0 <= int(seg) < len(curr):
                curr = curr[int(seg)]
            else:
                return default() if callable(default) else default
        return curr

    @staticmethod
    def set(target: dict[str, Any], key: str, value: Any) -> dict[str, Any]:
        keys = str(key).split(".")
        curr = target
        for k in keys[:-1]:
            if k not in curr or not isinstance(curr[k], dict):
                curr[k] = {}
            curr = curr[k]
        curr[keys[-1]] = value
        return target

    @staticmethod
    def only(target: dict[str, Any], keys: Iterable[str]) -> dict[str, Any]:
        return {k: target[k] for k in keys if k in target}

    @staticmethod
    def except_keys(target: dict[str, Any], keys: Iterable[str]) -> dict[str, Any]:
        ex = set(keys)
        return {k: v for k, v in target.items() if k not in ex}


class Collection:
    def __init__(self, items: Any = None) -> None:
        if isinstance(items, Collection):
            self.items = list(items.items)
        elif items is None:
            self.items = []
        elif isinstance(items, (list, tuple, set)):
            self.items = list(items)
        else:
            self.items = [items]

    def all(self) -> list[Any]: return list(self.items)
    def count(self) -> int: return len(self.items)
    def is_empty(self) -> bool: return len(self.items) == 0
    def first(self, pred: Callable[[Any], bool] | None = None, default: Any = None) -> Any:
        if pred is None:
            return self.items[0] if self.items else default
        return next((x for x in self.items if pred(x)), default)

    def map(self, fn: Callable[[Any], Any]) -> Collection: return Collection([fn(x) for x in self.items])
    def filter(self, fn: Callable[[Any], bool] | None = None) -> Collection:
        return Collection([x for x in self.items if (fn(x) if fn else x)])

    def where(self, key: str, value: Any) -> Collection:
        return self.filter(lambda x: (Arr.get(x, key) if isinstance(x, dict) else getattr(x, key, None)) == value)

    def pluck(self, key: str) -> Collection:
        return Collection([Arr.get(x, key) if isinstance(x, dict) else getattr(x, key, None) for x in self.items])

    def sum(self, key: str | None = None) -> float:
        if key is None:
            return sum(float(x or 0) for x in self.items)
        return sum(float((Arr.get(x, key) if isinstance(x, dict) else getattr(x, key, 0)) or 0) for x in self.items)

    def to_list(self) -> list[Any]:
        return [x.to_dict() if hasattr(x, "to_dict") else x for x in self.items]

    def __len__(self) -> int: return len(self.items)
    def __iter__(self): return iter(self.items)
    def __getitem__(self, idx: int) -> Any: return self.items[idx]


def collect(items: Any = None) -> Collection:
    return Collection(items)


class _FacadeMeta(type):
    def __getattr__(cls, name: str) -> Any:
        return getattr(cls.get_facade_root(), name)


class Facade(metaclass=_FacadeMeta):
    _app: Any = None
    _resolved_instances: dict[Any, Any] = {}
    _accessor: str = ""

    @classmethod
    def set_facade_application(cls, application: Any) -> None:
        Facade._app = application

    @classmethod
    def get_facade_root(cls) -> Any:
        acc = cls._accessor
        if acc in Facade._resolved_instances:
            return Facade._resolved_instances[acc]
        if Facade._app is None:
            raise RuntimeError(f"Facade root not set for [{acc}].")
        inst = Facade._app.make(acc)
        if acc not in getattr(Facade._app, "scoped_instances", set()):
            Facade._resolved_instances[acc] = inst
        return inst

    @classmethod
    def swap(cls, instance: Any) -> Any:
        acc = cls._accessor
        Facade._resolved_instances[acc] = instance
        if Facade._app is not None:
            Facade._app.instance(acc, instance)
        return instance

    @classmethod
    def clear_resolved_instances(cls) -> None:
        Facade._resolved_instances.clear()


class App(Facade): _accessor = "app"
class Config(Facade): _accessor = "config"
class Log(Facade): _accessor = "log"
class Route(Facade): _accessor = "router"
class URL(Facade): _accessor = "url"
class View(Facade): _accessor = "view"
class DB(Facade): _accessor = "db"
class Schema(Facade): _accessor = "schema"
class Auth(Facade): _accessor = "auth"
class Gate(Facade): _accessor = "gate"
class Crypt(Facade): _accessor = "encrypter"
class Hash(Facade): _accessor = "hash"
class Cache(Facade): _accessor = "cache"
class Event(Facade): _accessor = "events"
class Queue(Facade): _accessor = "queue"
class Bus(Facade): _accessor = "bus"
class Mail(Facade): _accessor = "mail"
class Notification(Facade): _accessor = "notification"
class Storage(Facade): _accessor = "filesystem"
class Schedule(Facade): _accessor = "schedule"
class Broadcast(Facade): _accessor = "broadcast"
class Lang(Facade): _accessor = "translator"


def app(abstract: Any = None, **params: Any) -> Any:
    inst = Container.get_instance()
    return inst if abstract is None else inst.make(abstract, **params)


def config(key: str | None = None, default: Any = None) -> Any:
    repo = app("config")
    return repo if key is None else repo.get(key, default)


def route(name: str, **params: Any) -> str:
    return app("url").route(name, params)


def url(path: str = "", **params: Any) -> str:
    return app("url").to(path, params)


def view(name: str, data: dict[str, Any] | None = None) -> Any:
    return app("view").make(name, data or {})


def __(key: str, replace: dict[str, Any] | None = None, locale: str | None = None) -> str:
    return app("translator").get(key, replace or {}, locale)


def abort(status: int, message: str = "", headers: dict[str, str] | None = None) -> None:
    raise app("http.exception.factory")(status, message, headers or {})
