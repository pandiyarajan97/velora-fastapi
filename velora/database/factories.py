"""Database Seeder & Factory for SQLAlchemy 2.0 Models."""

from __future__ import annotations

import copy
import random
import secrets
import uuid
from typing import Any

from ..support.utils import Collection

_FIRST = ["Taylor", "Ada", "Linus", "Grace", "Alan", "Nadia", "Liam", "Sophia"]
_LAST = ["Otwell", "Lovelace", "Torvalds", "Hopper", "Turing", "Keller", "Vance", "Patel"]
_WORDS = ["fastapi", "velora", "laravel", "sqlalchemy", "pydantic", "uvicorn", "enterprise", "schema", "pipeline", "token"]


class _Fake:
    def name(self) -> str: return f"{random.choice(_FIRST)} {random.choice(_LAST)}"
    def unique_email(self) -> str: return f"{str(uuid.uuid4())[:8]}@example.com"
    def sentence(self, n: int = 5) -> str: return " ".join(random.choice(_WORDS) for _ in range(n)).capitalize() + "."
    def paragraph(self, n: int = 3) -> str: return " ".join(self.sentence() for _ in range(n))
    def word(self) -> str: return random.choice(_WORDS)


fake = _Fake()


class Seeder:
    def __init__(self, app: Any = None) -> None:
        self.app = app

    def run(self) -> None:
        pass

    def call(self, classes: list[type[Seeder]]) -> None:
        for cls in classes:
            cls(self.app).run()


class Factory:
    def __init__(self, model_cls: Any) -> None:
        self.model_cls = model_cls
        self._count: int | None = None
        self._states: list[Any] = []

    def definition(self, faker: _Fake) -> dict[str, Any]:
        return {}

    def clone(self) -> Factory:
        c = copy.copy(self)
        c._states = list(self._states)
        return c

    def count(self, n: int) -> Factory:
        c = self.clone()
        c._count = n
        return c

    def state(self, s: dict[str, Any] | Any) -> Factory:
        c = self.clone()
        c._states.append(s)
        return c

    def _build_attrs(self, overrides: dict[str, Any] | None = None) -> dict[str, Any]:
        attrs = dict(self.definition(fake))
        for s in self._states:
            attrs.update(s(attrs, fake) if callable(s) else s)
        attrs.update(overrides or {})
        return attrs

    def make_one(self, overrides: dict[str, Any] | None = None) -> Any:
        return self.model_cls(**self._build_attrs(overrides))

    def create_one(self, overrides: dict[str, Any] | None = None) -> Any:
        obj = self.make_one(overrides)
        obj.save()
        return obj

    def create(self, overrides: dict[str, Any] | None = None) -> Any:
        if self._count is None:
            return self.create_one(overrides)
        return Collection([self.create_one(overrides) for _ in range(self._count)])
