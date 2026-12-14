"""Registers all core Velora FastAPI subsystems into the IoC Container."""

from __future__ import annotations

from ..database.eloquent import Model
from ..database.manager import DatabaseManager
from ..database.migrations import Migrator, SchemaManager
from ..foundation.application import ServiceProvider
from ..http.exceptions import create_http_exception, register_exception_handlers
from ..http.middleware import (
    AuthenticateMiddleware, AuthorizeMiddleware, RateLimiter,
    RequestContextMiddleware, ThrottleRequests, configure_cors,
)
from ..routing.router import Router, UrlGenerator
from ..security.auth import AuthManager, Encrypter, Gate, HashManager
from ..services.registry import (
    BroadcastManager, BusDispatcher, CacheManager, EventDispatcher,
    FilesystemManager, Mailer, NotificationManager, QueueManager, Schedule,
)
from ..view.jinja import ViewFactory


class VeloraServiceProvider(ServiceProvider):
    def register(self) -> None:
        app = self.app
        app.singleton("router", lambda a: Router(a))
        app.singleton("url", lambda a: UrlGenerator(a, a.make("router")))
        app.singleton("http.exception.factory", lambda _a: create_http_exception)

        app.singleton("hash", lambda _a: HashManager())
        app.singleton("encrypter", lambda a: Encrypter(a.make("config").get("app.key", "velora-default-32-byte-secret-key")))

        def make_db(a):
            db = DatabaseManager(a)
            Model.set_connection_resolver(db)
            return db

        app.singleton("db", make_db)
        app.singleton("schema", lambda a: SchemaManager(a.make("db")))
        app.singleton("migrator", lambda a: Migrator(a.make("db"), a.make("schema"), a.database_path("migrations")))

        app.singleton("view", lambda a: ViewFactory(a, a.resource_path("views")))
        app.singleton("cache", lambda a: CacheManager(a))
        app.singleton("rate.limiter", lambda a: RateLimiter(a.make("cache")))

        app.singleton("auth", lambda a: AuthManager(a))
        app.singleton("gate", lambda a: Gate(a))

        app.singleton("events", lambda a: EventDispatcher(a))
        app.singleton("broadcast", lambda a: BroadcastManager(a))
        app.singleton("queue", lambda a: QueueManager(a))
        app.singleton("bus", lambda a: BusDispatcher(a))
        app.singleton("mail", lambda a: Mailer(a))
        app.singleton("notification", lambda a: NotificationManager(a))
        app.singleton("filesystem", lambda a: FilesystemManager(a))
        app.singleton("schedule", lambda a: Schedule(a))

    def boot(self) -> None:
        if self.app.bound("db"):
            Model.set_connection_resolver(self.app.make("db"))

        fa = self.app.fastapi
        if fa is not None:
            configure_cors(fa, self.app)
            fa.add_middleware(RequestContextMiddleware, velora_app=self.app)
            register_exception_handlers(fa, self.app)
