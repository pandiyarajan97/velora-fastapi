# Velora FastAPI Framework

**An enterprise Laravel-inspired Python framework built on FastAPI, Uvicorn, SQLAlchemy 2.0, and Pydantic v2.**

Velora FastAPI combines **FastAPI's** high-performance ASGI engine, Pydantic v2 validation, and automatic OpenAPI (`/docs`, `/redoc`) with **Taylor Otwell's Laravel architecture**: IoC Container, Service Providers, Facades, Fluent Router + `api_resource`, Route Model Binding, Eloquent Active Record over SQLAlchemy 2.0, Gates & Policies, Sanctum/JWT Auth, Queues, Scheduler, Mail, Notifications, Storage, Typer/Rich `craft` CLI, and `TestCase` over FastAPI's `TestClient`.

---

## Architecture Stack

| Layer | Underlying Engine | Velora Laravel Abstraction |
| :--- | :--- | :--- |
| **Web / ASGI** | FastAPI + Starlette + Uvicorn | `Route`, `Router`, `RequestContextMiddleware`, `UrlGenerator`, `/docs` OpenAPI |
| **Validation** | Pydantic v2 + `email-validator` | `FormRequest` (`authorize()` + schema fields + Laravel `422` error format) |
| **ORM & DB** | SQLAlchemy 2.0 | `Model` Active Record (`create`, `find_or_fail`, `where`, `with_relations`, `paginate`, `SoftDeleteMixin`, `observe`), `Migrator`, `Factory`, `Seeder` |
| **Auth & Crypto** | `bcrypt`, `python-jose`, `cryptography` | `Hash`, `Crypt` (`Fernet`), `Auth` (Sanctum PAT + HS256 JWT), `Gate` & `Policy` |
| **Views** | Jinja2 | `ViewFactory`, `view('welcome', {...})` |
| **CLI** | Typer + Rich | `python3 craft.py` (`serve`, `route:list`, `migrate`, `db:seed`, `make:*`, `tinker`, `test`) |
| **Testing** | `fastapi.testclient.TestClient` | `TestCase` (`acting_as`, `with_token`, `assert_created`, `assert_json_validation_errors`) |

---

## Quick Start

```bash
cd velora-fastapi

# 1. Install dependencies & configure environment
python3 -m venv .venv && source .venv/bin/activate
pip install -e .
cp .env.example .env
python3 craft.py key:generate

# 2. Run SQLAlchemy migrations & seed starter records
python3 craft.py migrate
python3 craft.py db:seed

# 3. Inspect registered routes
python3 craft.py route:list

# 4. Run the automated test suite
python3 craft.py test

# 5. Start Uvicorn server (with Swagger UI at /docs)
python3 craft.py serve --port 8000 --reload
```

## Documentation

- [Developer Guide (Markdown)](docs/developer-guide.md)
- [Developer Guide (PDF)](docs/Velora-FastAPI-Developer-Guide.pdf)
