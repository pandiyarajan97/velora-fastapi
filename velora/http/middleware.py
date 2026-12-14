"""ASGI Middleware, RateLimiter, and Auth/Gate route middleware."""

from __future__ import annotations

import math
import time
from typing import Any

from fastapi import Request
from fastapi.middleware.cors import CORSMiddleware
from starlette.middleware.base import BaseHTTPMiddleware

from .exceptions import (
    AuthenticationException,
    AuthorizationException,
    MaintenanceModeException,
    ThrottleRequestsException,
)


class RateLimiter:
    def __init__(self, cache: Any) -> None:
        self.cache = cache

    def too_many_attempts(self, key: str, max_attempts: int) -> bool:
        return self.attempts(key) >= max_attempts

    def hit(self, key: str, decay_seconds: int = 60) -> int:
        timer_key = f"{key}:timer"
        if not self.cache.has(timer_key):
            self.cache.put(timer_key, time.time() + decay_seconds, decay_seconds)
            self.cache.put(key, 1, decay_seconds)
            return 1
        return self.cache.increment(key, 1)

    def attempts(self, key: str) -> int:
        return int(self.cache.get(key, 0) or 0)

    def remaining(self, key: str, max_attempts: int) -> int:
        return max(0, max_attempts - self.attempts(key))

    def available_in(self, key: str) -> int:
        exp = float(self.cache.get(f"{key}:timer", 0) or 0)
        return max(0, math.ceil(exp - time.time()))


class RequestContextMiddleware(BaseHTTPMiddleware):
    """Isolates ContextVar request scope & binds current Request into the IoC container."""

    def __init__(self, app: Any, velora_app: Any) -> None:
        super().__init__(app)
        self.velora_app = velora_app

    async def dispatch(self, request: Request, call_next: Any):
        with self.velora_app.scope():
            self.velora_app.instance("request", request)
            if self.velora_app.is_down_for_maintenance():
                data = self.velora_app.get_maintenance_data() or {}
                if not (data.get("secret") and request.url.path == f"/{data['secret']}"):
                    raise MaintenanceModeException(data.get("message", "Service Unavailable"), int(data.get("retry", 60)))

            response = await call_next(request)
            response.headers.setdefault("X-Content-Type-Options", "nosniff")
            response.headers.setdefault("X-Frame-Options", "SAMEORIGIN")
            response.headers.setdefault("Referrer-Policy", "strict-origin-when-cross-origin")
            self.velora_app.forget_scoped_instances()
            return response


def configure_cors(fastapi_app: Any, velora_app: Any) -> None:
    cfg = velora_app.make("config").get("cors", {})
    fastapi_app.add_middleware(
        CORSMiddleware,
        allow_origins=cfg.get("allowed_origins", ["*"]),
        allow_credentials=bool(cfg.get("supports_credentials", False)),
        allow_methods=cfg.get("allowed_methods", ["*"]),
        allow_headers=cfg.get("allowed_headers", ["*"]),
    )


class ThrottleRequests:
    def __init__(self, app: Any) -> None:
        self.app = app

    def check(self, request: Request, max_attempts: str = "60", decay_minutes: str = "1") -> dict[str, str]:
        limiter = self.app.make("rate.limiter")
        max_att = int(max_attempts)
        decay_sec = int(float(decay_minutes) * 60)
        ident = request.client.host if request.client else "127.0.0.1"
        key = f"throttle:{request.method}:{request.url.path}:{ident}"
        if limiter.too_many_attempts(key, max_att):
            raise ThrottleRequestsException("Too Many Attempts.", {
                "Retry-After": str(limiter.available_in(key)),
                "X-RateLimit-Limit": str(max_att),
                "X-RateLimit-Remaining": "0",
            })
        limiter.hit(key, decay_sec)
        return {
            "X-RateLimit-Limit": str(max_att),
            "X-RateLimit-Remaining": str(limiter.remaining(key, max_att)),
        }


class AuthenticateMiddleware:
    def __init__(self, app: Any) -> None:
        self.app = app

    def handle(self, request: Request, *guards: str) -> None:
        auth = self.app.make("auth")
        for g in (guards or (None,)):
            if auth.guard(g).check():
                auth.should_use(g)
                return
        raise AuthenticationException("Unauthenticated.")


class AuthorizeMiddleware:
    def __init__(self, app: Any) -> None:
        self.app = app

    def handle(self, request: Request, ability: str, *models: str) -> None:
        gate = self.app.make("gate")
        resolved = [request.path_params.get(m, m) for m in models]
        if not gate.allows(ability, *resolved):
            raise AuthorizationException(f"This action [{ability}] is unauthorized.")
