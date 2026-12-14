"""ServiceProvider & VeloraApplication wrapping FastAPI with ASGI lifespan."""

from __future__ import annotations

import contextlib
import json
from pathlib import Path
from typing import Any, Callable

from fastapi import FastAPI

from ..config.repository import ConfigRepository, EnvLoader
from ..container.container import Container
from ..log.manager import LogManager, Translator
from ..support.utils import Facade


class ServiceProvider:
    def __init__(self, app: Any) -> None:
        self.app = app

    def register(self) -> None:
        pass

    def boot(self) -> None:
        pass


class Application(Container):
    VERSION = "1.0.0"

    def __init__(self, base_path: str | Path | None = None) -> None:
        super().__init__()
        self._base_path = Path(base_path or Path.cwd()).resolve()
        self._has_been_bootstrapped = False
        self._booted = False
        self.service_providers: list[Any] = []
        self.loaded_providers: set[Any] = set()
        self.terminating_callbacks: list[Callable[[Application], Any]] = []
        self._running_in_console = False
        self.fastapi: FastAPI | None = None
        self._register_base_bindings()

    def base_path(self, sub: str = "") -> Path: return self._base_path / sub if sub else self._base_path
    def app_path(self, sub: str = "") -> Path: return self.base_path("app") / sub if sub else self.base_path("app")
    def config_path(self, sub: str = "") -> Path: return self.base_path("config") / sub if sub else self.base_path("config")
    def database_path(self, sub: str = "") -> Path: return self.base_path("database") / sub if sub else self.base_path("database")
    def storage_path(self, sub: str = "") -> Path: return self.base_path("storage") / sub if sub else self.base_path("storage")
    def resource_path(self, sub: str = "") -> Path: return self.base_path("resources") / sub if sub else self.base_path("resources")

    def _register_base_bindings(self) -> None:
        Container.set_instance(self)
        Facade.clear_resolved_instances()
        Facade.set_facade_application(self)
        self.instance("app", self)
        self.instance(Application, self)
        self.instance(Container, self)

    def environment(self, *envs: str) -> str | bool:
        curr = self.make("config").get("app.env", "production")
        return curr in envs if envs else curr

    def is_local(self) -> bool: return bool(self.environment("local"))
    def is_production(self) -> bool: return bool(self.environment("production"))
    def running_unit_tests(self) -> bool: return bool(self.environment("testing"))

    def is_down_for_maintenance(self) -> bool:
        return self.storage_path("framework/down").exists()

    def get_maintenance_data(self) -> dict[str, Any] | None:
        df = self.storage_path("framework/down")
        if not df.exists():
            return None
        try:
            return json.loads(df.read_text(encoding="utf-8"))
        except Exception:
            return {"retry": 60}

    def bootstrap(self, env_file: str = ".env", console: bool = False) -> Application:
        if self._has_been_bootstrapped:
            return self
        self._running_in_console = console
        EnvLoader.load(self.base_path(env_file))

        config = ConfigRepository()
        cached_cfg = self.storage_path("framework/cache/config.json")
        if cached_cfg.exists():
            config.items = json.loads(cached_cfg.read_text(encoding="utf-8"))
        else:
            config.load_directory(self.config_path())
        self.instance("config", config)

        app_inst = self

        @contextlib.asynccontextmanager
        async def lifespan(_fa: FastAPI):
            yield
            app_inst.terminate()

        self.fastapi = FastAPI(
            title=str(config.get("app.name", "Velora FastAPI")),
            version=self.VERSION,
            debug=bool(config.get("app.debug", False)),
            lifespan=lifespan,
        )
        self.instance("fastapi", self.fastapi)

        self.singleton("log", lambda a: LogManager(a))
        self.singleton(
            "translator",
            lambda a: Translator(self.resource_path("lang"), config.get("app.locale", "en"), config.get("app.fallback_locale", "en")),
        )

        for provider_cls in config.get("app.providers", []):
            self.register(provider_cls)

        self.boot()
        self._has_been_bootstrapped = True
        return self

    def register(self, provider_cls: Any) -> Any:
        if provider_cls in self.loaded_providers:
            for p in self.service_providers:
                if isinstance(p, provider_cls):
                    return p
        prov = provider_cls(self) if isinstance(provider_cls, type) else provider_cls
        prov.register()
        self.service_providers.append(prov)
        self.loaded_providers.add(provider_cls)
        if self._booted and hasattr(prov, "boot"):
            prov.boot()
        return prov

    def boot(self) -> None:
        if self._booted:
            return
        for p in self.service_providers:
            if hasattr(p, "boot"):
                p.boot()
        self._booted = True

    def terminating(self, cb: Callable[[Application], Any]) -> Application:
        self.terminating_callbacks.append(cb)
        return self

    def terminate(self) -> None:
        for cb in self.terminating_callbacks:
            cb(self)
