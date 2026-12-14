"""Jinja2 ViewFactory with Laravel View.share() and route()/url() helpers."""

from __future__ import annotations

from pathlib import Path
from typing import Any

from fastapi.responses import HTMLResponse
from jinja2 import Environment, FileSystemLoader, select_autoescape


class ViewResponse:
    def __init__(self, factory: ViewFactory, name: str, data: dict[str, Any] | None = None) -> None:
        self.factory = factory
        self.name = name
        self.data = dict(data or {})

    def render(self) -> str:
        return self.factory.render(self.name, self.data)

    def to_response(self, request: Any = None) -> HTMLResponse:
        return HTMLResponse(self.render(), status_code=200)


class ViewFactory:
    def __init__(self, app: Any, views_path: str | Path) -> None:
        self.app = app
        self.views_path = Path(views_path)
        self.views_path.mkdir(parents=True, exist_ok=True)
        self.env = Environment(
            loader=FileSystemLoader(str(self.views_path)),
            autoescape=select_autoescape(["html", "xml"]),
        )
        self.shared: dict[str, Any] = {}

    def share(self, key: str | dict[str, Any], value: Any = None) -> ViewFactory:
        if isinstance(key, dict):
            self.shared.update(key)
        else:
            self.shared[key] = value
        return self

    def make(self, name: str, data: dict[str, Any] | None = None) -> ViewResponse:
        return ViewResponse(self, name, data)

    def render(self, name: str, data: dict[str, Any] | None = None) -> str:
        norm = name.replace(".", "/")
        for suffix in (".html", ".j2", ""):
            candidate = self.views_path / f"{norm}{suffix}"
            if candidate.exists():
                tpl = self.env.get_template(f"{norm}{suffix}")
                ctx = {
                    **self.shared,
                    **(data or {}),
                    "route": lambda rname, **p: self.app.make("url").route(rname, p),
                    "url": lambda p="", **q: self.app.make("url").to(p, q),
                }
                return tpl.render(**ctx)
        raise FileNotFoundError(f"View [{name}] not found in [{self.views_path}].")
