from velora import VeloraServiceProvider, env
from app.Providers.app_service_provider import AppServiceProvider

config = {
    "name": env("APP_NAME", "Velora FastAPI"),
    "env": env("APP_ENV", "local"),
    "debug": env("APP_DEBUG", True),
    "url": env("APP_URL", "http://127.0.0.1:8000"),
    "key": env("APP_KEY", "base64:dGhpc2lzYTMyYnl0ZXNlY3JldGtleWZvcnZlbG9yYSE="),
    "locale": "en",
    "fallback_locale": "en",
    "providers": [VeloraServiceProvider, AppServiceProvider],
}
