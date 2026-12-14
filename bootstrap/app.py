from pathlib import Path
from velora import (
    Application,
    AuthenticateMiddleware,
    AuthorizeMiddleware,
    ThrottleRequests,
)
from routes.api import register_api_routes
from routes.web import register_web_routes

ROOT_PATH = Path(__file__).resolve().parent.parent


def create_application(env_file: str = ".env", console: bool = False, base_path: Path = ROOT_PATH):
    v_app = Application(base_path)
    v_app.bootstrap(env_file=env_file, console=console)

    router = v_app.make("router")
    router.middleware_group("api", ["throttle:60,1"])
    router.alias_middleware("auth", AuthenticateMiddleware)
    router.alias_middleware("can", AuthorizeMiddleware)
    router.alias_middleware("throttle", ThrottleRequests)

    register_web_routes()
    register_api_routes()
    router.mount_to_fastapi(v_app.fastapi)

    return v_app, v_app.fastapi, router


# ASGI entrypoint for `uvicorn bootstrap.app:fastapi_app`
velora_app, fastapi_app, _ = create_application()
