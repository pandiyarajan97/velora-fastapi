from datetime import datetime, timezone
from velora import Route, view


def register_web_routes() -> None:
    Route.get(
        "/",
        lambda: view(
            "welcome",
            {
                "version": "1.0.0",
                "title": "Velora FastAPI Framework",
                "subtitle": "Laravel developer happiness powered by FastAPI, Uvicorn, Pydantic v2, and SQLAlchemy 2.0.",
                "features": [
                    "FastAPI ASGI Engine + Automatic OpenAPI /docs & /redoc",
                    "SQLAlchemy 2.0 Eloquent Active Record, SoftDeletes & Eager Loading",
                    "Pydantic v2 FormRequests + JsonResource Transformers",
                    "Sanctum PAT + JWT Auth, Policies, bcrypt & Fernet Encryption",
                    "Typer + Rich Craft CLI & FastAPI TestClient Harness",
                ],
            },
        ),
        tags=["Web"],
    ).name("home")

    Route.get("/health", lambda: {"status": "ok", "timestamp": datetime.now(timezone.utc).isoformat()}, tags=["Web"]).name("health")
