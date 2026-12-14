"""Velora Router & UrlGenerator integrated directly with FastAPI APIRouter/OpenAPI."""

from __future__ import annotations

import hashlib
import hmac
import inspect
import json
import re
import time
from typing import Any, Callable, get_type_hints
from urllib.parse import parse_qs, quote, urlencode, urlparse

from fastapi import Request, Response
from fastapi.responses import HTMLResponse, JSONResponse
from fastapi.routing import APIRoute

from ..http.exceptions import AuthorizationException
from ..http.form_request import FormRequest
from ..support.utils import Str


class RouteRecord:
    def __init__(self, methods: list[str], uri: str, action: Any, name: str | None = None, middleware: list[Any] | None = None) -> None:
        self.methods = [m.upper() for m in methods]
        self.uri = uri if uri.startswith("/") else f"/{uri}"
        self.action = action
        self._name = name
        self._middleware = list(middleware or [])
        self._tags: list[str] = []

    def name(self, route_name: str) -> RouteRecord:
        self._name = f"{self._name}{route_name}" if self._name else route_name
        return self

    def get_name(self) -> str | None:
        return self._name

    def middleware(self, *mw: Any) -> RouteRecord:
        for item in mw:
            self._middleware.extend(item if isinstance(item, list) else [item])
        return self

    def get_middleware(self) -> list[Any]:
        return list(self._middleware)

    def tags(self, *tags: str) -> RouteRecord:
        self._tags.extend(tags)
        return self


class _GroupContext:
    def __init__(self, router: Router, attrs: dict[str, Any]) -> None:
        self.router = router
        self.attrs = attrs

    def __enter__(self) -> Router:
        self.router.group_stack.append(self.attrs)
        return self.router

    def __exit__(self, *args: Any) -> None:
        self.router.group_stack.pop()


class Router:
    def __init__(self, app: Any) -> None:
        self.app = app
        self.routes: list[RouteRecord] = []
        self.group_stack: list[dict[str, Any]] = []
        self.middleware_aliases: dict[str, Any] = {}
        self.middleware_groups: dict[str, list[Any]] = {}
        self.binders: dict[str, Callable[..., Any]] = {}
        self.model_binders: dict[str, tuple[Any, Callable[..., Any] | None]] = {}

    def get(self, uri: str, action: Any, **meta: Any) -> RouteRecord: return self.add_route(["GET"], uri, action, **meta)
    def post(self, uri: str, action: Any, **meta: Any) -> RouteRecord: return self.add_route(["POST"], uri, action, **meta)
    def put(self, uri: str, action: Any, **meta: Any) -> RouteRecord: return self.add_route(["PUT"], uri, action, **meta)
    def patch(self, uri: str, action: Any, **meta: Any) -> RouteRecord: return self.add_route(["PATCH"], uri, action, **meta)
    def delete(self, uri: str, action: Any, **meta: Any) -> RouteRecord: return self.add_route(["DELETE"], uri, action, **meta)
    def match(self, methods: list[str], uri: str, action: Any, **meta: Any) -> RouteRecord: return self.add_route(methods, uri, action, **meta)

    def api_resource(self, name: str, controller: Any, parameter: str | None = None, tags: list[str] | None = None) -> list[RouteRecord]:
        param = parameter or Str.singular(name.split("/")[-1])
        prefix = name.strip("/")
        dot = prefix.replace("/", ".")
        tag_list = tags or [Str.studly(prefix)]
        return [
            self.get(f"/{prefix}", (controller, "index"), tags=tag_list).name(f"{dot}.index"),
            self.post(f"/{prefix}", (controller, "store"), tags=tag_list).name(f"{dot}.store"),
            self.get(f"/{prefix}/{{{param}}}", (controller, "show"), tags=tag_list).name(f"{dot}.show"),
            self.match(["PUT", "PATCH"], f"/{prefix}/{{{param}}}", (controller, "update"), tags=tag_list).name(f"{dot}.update"),
            self.delete(f"/{prefix}/{{{param}}}", (controller, "destroy"), tags=tag_list).name(f"{dot}.destroy"),
        ]

    def group(self, attributes: dict[str, Any]) -> _GroupContext:
        return _GroupContext(self, attributes)

    def alias_middleware(self, name: str, mw: Any) -> Router:
        self.middleware_aliases[name] = mw
        return self

    def middleware_group(self, name: str, mws: list[Any]) -> Router:
        self.middleware_groups[name] = list(mws)
        return self

    def bind(self, key: str, binder: Callable[..., Any]) -> Router:
        self.binders[key] = binder
        return self

    def model(self, key: str, model_cls: Any, resolver: Callable[..., Any] | None = None) -> Router:
        self.model_binders[key] = (model_cls, resolver)
        return self

    def add_route(self, methods: list[str], uri: str, action: Any, **meta: Any) -> RouteRecord:
        full_uri = uri if uri.startswith("/") else f"/{uri}"
        middlewares: list[Any] = []
        name_prefix = ""
        tags: list[str] = list(meta.get("tags", []))

        for grp in self.group_stack:
            if grp.get("prefix"):
                clean = str(grp["prefix"]).strip("/")
                if clean:
                    full_uri = f"/{clean}" if full_uri == "/" else f"/{clean}{full_uri}"
            if grp.get("middleware"):
                mw = grp["middleware"]
                middlewares.extend(mw if isinstance(mw, list) else [mw])
            if grp.get("as"):
                name_prefix += str(grp["as"])
            if grp.get("tags"):
                tags.extend(grp["tags"])

        rec = RouteRecord(methods, full_uri, action, name=name_prefix or None, middleware=middlewares)
        rec._tags = tags
        self.routes.append(rec)
        return rec

    def get_routes(self) -> list[RouteRecord]:
        return list(self.routes)

    def get_by_name(self, name: str) -> RouteRecord | None:
        for r in self.routes:
            if r.get_name() == name:
                return r
        return None

    def _expand_middleware(self, mw_list: list[Any]) -> list[tuple[str, list[str]]]:
        expanded: list[tuple[str, list[str]]] = []
        for item in mw_list:
            if isinstance(item, str):
                name, *rest = item.split(":", 1)
                params = rest[0].split(",") if rest else []
                if name in self.middleware_groups:
                    expanded.extend(self._expand_middleware(self.middleware_groups[name]))
                else:
                    expanded.append((name, params))
        return expanded

    def mount_to_fastapi(self, fastapi_app: Any) -> None:
        """Compile all registered RouteRecords onto the FastAPI application."""
        for rec in self.routes:
            endpoint = self._build_fastapi_endpoint(rec)
            for method in rec.methods:
                op_id = f"{rec.get_name() or rec.uri}_{method.lower()}"
                fastapi_app.add_api_route(
                    path=rec.uri,
                    endpoint=endpoint,
                    methods=[method],
                    name=rec.get_name(),
                    operation_id=op_id,
                    tags=rec._tags or None,
                )

    def _build_fastapi_endpoint(self, rec: RouteRecord) -> Callable[..., Any]:
        router = self
        app = self.app

        async def endpoint(request: Request):
            # 1. Run route middleware (throttle, auth, can)
            extra_headers: dict[str, str] = {}
            for mw_name, mw_params in router._expand_middleware(rec.get_middleware()):
                target = router.middleware_aliases.get(mw_name)
                if target is None:
                    continue
                inst = app.make(target) if inspect.isclass(target) else target
                if hasattr(inst, "check"):
                    extra_headers.update(inst.check(request, *mw_params))
                elif hasattr(inst, "handle"):
                    inst.handle(request, *mw_params)

            # 2. Resolve path params + Route Model Binding
            path_args: dict[str, Any] = {}
            for key, val in request.path_params.items():
                if key in router.binders:
                    path_args[key] = router.binders[key](val, rec)
                elif key in router.model_binders:
                    mcls, res_fn = router.model_binders[key]
                    path_args[key] = res_fn(val, rec) if res_fn else mcls.find_or_fail(val)
                else:
                    path_args[key] = val

            # 3. Resolve controller / callable & FormRequest validation
            action = rec.action
            if isinstance(action, (tuple, list)) and len(action) == 2:
                ctrl_cls, method_name = action
                ctrl = app.make(ctrl_cls) if inspect.isclass(ctrl_cls) else ctrl_cls
                fn = getattr(ctrl, method_name)
                form_req_cls = getattr(ctrl_cls, "form_requests", {}).get(method_name) or router._infer_form_request(fn)
            else:
                fn = action
                form_req_cls = router._infer_form_request(fn)

            sig = inspect.signature(fn)
            call_kwargs: dict[str, Any] = {}
            call_args: list[Any] = []

            if form_req_cls is not None:
                raw_body = await router._read_json_or_form(request)
                fr = form_req_cls(**raw_body)
                curr_user = app.make("auth").user() if app.bound("auth") else None
                if not fr.authorize(request, curr_user):
                    raise AuthorizationException("This action is unauthorized.")
                first_arg = fr
            else:
                first_arg = request

            # Bind parameters smartly by parameter name or position
            params_list = [p for n, p in sig.parameters.items() if n != "self"]
            for idx, p in enumerate(params_list):
                if p.name in path_args:
                    call_kwargs[p.name] = path_args[p.name]
                elif p.name in ("request", "form_request") or (idx == 0 and form_req_cls is not None):
                    call_kwargs[p.name] = first_arg
                elif idx == 0 and p.name not in path_args:
                    call_kwargs[p.name] = first_arg

            res = fn(**call_kwargs)
            if inspect.isawaitable(res):
                res = await res

            resp = router._to_fastapi_response(res, request)
            for hk, hv in extra_headers.items():
                resp.headers[hk] = hv
            return resp

        return endpoint

    @staticmethod
    def _infer_form_request(fn: Callable[..., Any]) -> type[FormRequest] | None:
        try:
            hints = get_type_hints(fn)
        except Exception:
            hints = {}
        for h in hints.values():
            if inspect.isclass(h) and issubclass(h, FormRequest):
                return h
        return None

    @staticmethod
    async def _read_json_or_form(request: Request) -> dict[str, Any]:
        ct = request.headers.get("content-type", "").lower()
        if "application/json" in ct:
            try:
                data = await request.json()
                return data if isinstance(data, dict) else {}
            except Exception:
                return {}
        if "application/x-www-form-urlencoded" in ct or "multipart/form-data" in ct:
            form = await request.form()
            return dict(form)
        body = await request.body()
        if body:
            try:
                data = json.loads(body.decode("utf-8"))
                return data if isinstance(data, dict) else {}
            except Exception:
                pass
        return {}

    @staticmethod
    def _to_fastapi_response(result: Any, request: Request) -> Response:
        if isinstance(result, Response):
            return result
        if hasattr(result, "to_response") and callable(result.to_response):
            return result.to_response(request)
        if isinstance(result, (dict, list)):
            return JSONResponse(result)
        if isinstance(result, str):
            return HTMLResponse(result) if result.lstrip().startswith("<") else Response(result)
        return JSONResponse(result)


class UrlGenerator:
    def __init__(self, app: Any, router: Router) -> None:
        self.app = app
        self.router = router

    def base_url(self) -> str:
        if self.app.bound("request"):
            req = self.app.make("request")
            host = req.headers.get("host")
            if host:
                return f"{req.url.scheme}://{host}"
        return str(self.app.make("config").get("app.url", "http://127.0.0.1:8000")).rstrip("/")

    def to(self, path_str: str = "", query_params: dict[str, Any] | None = None, absolute: bool = True) -> str:
        clean = path_str if path_str.startswith("/") else f"/{path_str}"
        qs = urlencode({k: str(v) for k, v in (query_params or {}).items() if v is not None})
        rel = f"{clean}?{qs}" if qs else clean
        return f"{self.base_url()}{rel}" if absolute else rel

    def route(self, name: str, parameters: dict[str, Any] | None = None, absolute: bool = True) -> str:
        rec = self.router.get_by_name(name)
        if rec is None:
            raise ValueError(f"Route [{name}] not defined.")
        params = dict(parameters or {})
        used: set[str] = set()

        def repl(m: re.Match[str]) -> str:
            key = m.group(1)
            used.add(key)
            if key in params and params[key] is not None:
                v = params[key]
                return quote(str(v.get_route_key() if hasattr(v, "get_route_key") else v), safe="")
            raise ValueError(f"Missing parameter [{key}] for route [{name}].")

        uri = re.sub(r"\{([a-zA-Z0-9_]+)\}", repl, rec.uri)
        extra = {k: v for k, v in params.items() if k not in used}
        return self.to(uri, extra, absolute)

    def signed_route(self, name: str, parameters: dict[str, Any] | None = None, expiration: int | None = None, absolute: bool = True) -> str:
        params = dict(parameters or {})
        if expiration is not None:
            params["expires"] = int(time.time()) + int(expiration)
        unsigned = self.route(name, params, absolute=True)
        sig = self.sign_url(unsigned)
        sep = "&" if "?" in unsigned else "?"
        full = f"{unsigned}{sep}signature={sig}"
        if not absolute:
            p = urlparse(full)
            return f"{p.path}?{p.query}" if p.query else p.path
        return full

    def temporary_signed_route(self, name: str, expiration: int, parameters: dict[str, Any] | None = None, absolute: bool = True) -> str:
        return self.signed_route(name, parameters, expiration, absolute)

    def has_valid_signature(self, request: Request) -> bool:
        sig = request.query_params.get("signature")
        if not sig:
            return False
        exp = request.query_params.get("expires")
        if exp and int(exp) < int(time.time()):
            return False
        raw_url = str(request.url)
        parsed = urlparse(raw_url)
        qs_pairs = [(k, v[0]) for k, v in parse_qs(parsed.query, keep_blank_values=True).items() if k != "signature"]
        rebuilt = urlencode(qs_pairs)
        unsigned = f"{parsed.scheme}://{parsed.netloc}{parsed.path}" + (f"?{rebuilt}" if rebuilt else "")
        return hmac.compare_digest(sig, self.sign_url(unsigned))

    def sign_url(self, target_url: str) -> str:
        key = str(self.app.make("config").get("app.key", "velora-secret")).encode("utf-8")
        return hmac.new(key, target_url.encode("utf-8"), hashlib.sha256).hexdigest()
