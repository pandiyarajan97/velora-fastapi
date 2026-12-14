"""API Resources (JsonResource & ResourceCollection) returning FastAPI JSONResponse."""

from __future__ import annotations

from typing import Any

from fastapi.responses import JSONResponse

_MISSING = object()


class JsonResource:
    wrap: str | None = "data"

    def __init__(self, resource: Any) -> None:
        self.resource = resource
        self._additional: dict[str, Any] = {}
        self._status_code = 200

    @classmethod
    def make(cls, resource: Any) -> JsonResource:
        return cls(resource)

    @classmethod
    def collection(cls, resources: Any) -> ResourceCollection:
        return ResourceCollection(resources, cls)

    def status(self, code: int) -> JsonResource:
        self._status_code = code
        return self

    def to_dict(self, request: Any = None) -> dict[str, Any] | None:
        if self.resource is None:
            return None
        if hasattr(self.resource, "to_dict"):
            return self.resource.to_dict()
        return dict(self.resource) if isinstance(self.resource, dict) else {"value": self.resource}

    def when(self, condition: bool, value: Any, default: Any = _MISSING) -> Any:
        if condition:
            return value() if callable(value) else value
        return _MISSING if default is _MISSING else (default() if callable(default) else default)

    def when_loaded(self, relation: str, value: Any = _MISSING, default: Any = _MISSING) -> Any:
        if hasattr(self.resource, "relation_loaded"):
            loaded = self.resource.relation_loaded(relation)
        else:
            loaded = isinstance(self.resource, dict) and relation in self.resource
        if not loaded:
            return default if default is not _MISSING else _MISSING
        rel_val = self.resource.get_relation(relation) if hasattr(self.resource, "get_relation") else self.resource[relation]
        if value is _MISSING:
            return rel_val
        return value(rel_val) if callable(value) else value

    def additional(self, data: dict[str, Any]) -> JsonResource:
        self._additional.update(data)
        return self

    def resolve(self, request: Any = None) -> Any:
        raw = self.to_dict(request)
        if not isinstance(raw, dict):
            return raw
        cleaned: dict[str, Any] = {}
        for k, v in raw.items():
            if v is _MISSING:
                continue
            if isinstance(v, JsonResource):
                cleaned[k] = v.resolve(request)
            elif hasattr(v, "to_list"):
                cleaned[k] = v.to_list()
            elif hasattr(v, "to_dict"):
                cleaned[k] = v.to_dict()
            else:
                cleaned[k] = v
        return cleaned

    def to_response(self, request: Any = None) -> JSONResponse:
        data = self.resolve(request)
        payload = {self.wrap: data, **self._additional} if self.wrap else {**data, **self._additional}
        return JSONResponse(payload, status_code=self._status_code)


class ResourceCollection(JsonResource):
    def __init__(self, resource: Any, collects: type[JsonResource] = JsonResource) -> None:
        super().__init__(resource)
        self.collects = collects

    def resolve(self, request: Any = None) -> list[Any]:
        if isinstance(self.resource, dict) and "data" in self.resource:
            raw_items = self.resource["data"]
            items = raw_items.all() if hasattr(raw_items, "all") else list(raw_items)
        elif hasattr(self.resource, "all"):
            items = self.resource.all()
        else:
            items = list(self.resource or [])
        return [self.collects(item).resolve(request) for item in items]

    def to_response(self, request: Any = None) -> JSONResponse:
        data = self.resolve(request)
        meta = {"meta": self.resource["meta"]} if isinstance(self.resource, dict) and "meta" in self.resource else {}
        wrap = self.collects.wrap or "data"
        return JSONResponse({wrap: data, **meta, **self._additional}, status_code=self._status_code)
