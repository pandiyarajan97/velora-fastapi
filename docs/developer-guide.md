# Velora FastAPI Framework — Complete Developer Guide

## Chapter 1: Architecture & FastAPI Bootstrap

Velora FastAPI wraps a real **FastAPI** ASGI application (`bootstrap.app:fastapi_app`) inside Laravel's structured lifecycle: `EnvLoader` (`.env`), `ConfigRepository` (`config/*.py`), `VeloraServiceProvider`, `AppServiceProvider`, `RequestContextMiddleware` (`contextvars` scoped IoC bindings), CORS, Security Headers, and centralized Laravel-format exception handlers.

```bash
cd /Users/pandiyarajanss/Documents/framework/velora-fastapi

python3 craft.py migrate
python3 craft.py db:seed
python3 craft.py route:list
python3 craft.py serve --port 8000 --reload
```

Once running, visit:
- Web Jinja2 View: `http://127.0.0.1:8000/`
- Interactive OpenAPI Swagger UI: `http://127.0.0.1:8000/docs`
- ReDoc: `http://127.0.0.1:8000/redoc`

---

## Chapter 2: IoC Container, Service Providers & Facades

Velora's `Container` supports `bind`, `singleton`, `scoped` (`contextvars`), `when().needs().give()`, `tag`/`tagged`, `extend`, and automatic Python type-hint constructor injection:

```python
class OrderService:
    def __init__(self, db: DatabaseManager, mail: Mailer):
        self.db = db
        self.mail = mail

service = app.make(OrderService)
```

Service Providers register and boot services in `config/app.py`:

```python
class AppServiceProvider(ServiceProvider):
    def boot(self) -> None:
        self.app.make("auth").set_user_model(User)
        self.app.make("gate").policy(Post, PostPolicy)
        self.app.make("router").model("post", Post)
```

---

## Chapter 3: Routing, Route Model Binding & Signed URLs

Routes defined with the `Route` facade automatically mount onto FastAPI's router and OpenAPI schema:

```python
from velora import Route, URL, abort

with Route.group({"prefix": "api", "middleware": ["api"], "tags": ["Posts"]}):
    Route.get("/posts", (PostController, "index")).name("posts.index")
    Route.get("/posts/{post}", (PostController, "show")).name("posts.show")

    with Route.group({"middleware": ["auth:api"]}):
        Route.post("/posts", (PostController, "store")).name("posts.store")
        Route.match(["PUT", "PATCH"], "/posts/{post}", (PostController, "update")).name("posts.update")
        Route.delete("/posts/{post}", (PostController, "destroy")).name("posts.destroy")
```

Generate & verify HMAC-SHA256 expiring URLs:

```python
invite_url = URL.temporary_signed_route("invites.accept", 900, {"id": 42})
if not URL.has_valid_signature(request):
    abort(403, "Invalid or expired signature.")
```

---

## Chapter 4: Pydantic v2 FormRequests & JsonResource Transformers

Combine Pydantic v2 schema validation with Laravel `authorize()` and `422 {"message": ..., "errors": ...}` error payloads:

```python
from pydantic import Field
from velora import FormRequest, JsonResource

class StorePostRequest(FormRequest):
    title: str = Field(min_length=3, max_length=150)
    body: str = Field(min_length=10)
    published: bool = True

    def authorize(self, request, user) -> bool:
        return user is not None

class PostResource(JsonResource):
    def to_dict(self, request=None):
        return {
            "id": self.resource.id,
            "title": self.resource.title,
            "author": self.when_loaded("author", lambda a: {"id": a.id, "name": a.name}),
        }
```

---

## Chapter 5: SQLAlchemy 2.0 Eloquent Active Record ORM

Models inherit from `velora.Model` (`DeclarativeBase`), gaining Laravel's Active Record API on top of SQLAlchemy 2.0 (`Mapped`, `mapped_column`, `relationship`, `selectinload`):

```python
from sqlalchemy import Boolean, ForeignKey, Integer, String, Text
from sqlalchemy.orm import Mapped, mapped_column, relationship
from velora import Model, SoftDeleteMixin, TimestampMixin

class Post(Model, TimestampMixin, SoftDeleteMixin):
    __tablename__ = "posts"
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"))
    title: Mapped[str] = mapped_column(String(150))
    body: Mapped[str] = mapped_column(Text)
    published: Mapped[bool] = mapped_column(Boolean, default=True)

    author = relationship("User", back_populates="posts")
    fillable = ["user_id", "title", "body", "published"]

    @staticmethod
    def scope_published(query):
        return query.where(Post.published.is_(True))

# Expressive queries & eager loading
posts = Post.with_relations("author", "tags").published().latest("id").paginate(10, 1)
post = Post.find_or_fail(1)
post.delete()   # Soft delete (sets deleted_at)
post.restore()  # Restores row
```

---

## Chapter 6: Authentication, Policies, Encryption & Hashing

- **Hashing (`Hash`)**: Native `bcrypt` (`Hash.make()`, `Hash.check()`).
- **Encryption (`Crypt`)**: `cryptography.fernet.Fernet` authenticated encryption (`Crypt.encrypt()`, `Crypt.decrypt()`).
- **Auth (`Auth`)**: Revocable Sanctum Personal Access Tokens (`personal_access_tokens` table) + `python-jose` HS256 JWT fallback (`Auth.issue_token()`, `Auth.user()`, `Depends(Auth.require())`).
- **Authorization (`Gate` & `Policy`)**: `Gate.policy(Post, PostPolicy)`, `Gate.authorize("update", post)`.

---

## Chapter 7: Queues, Cache, Mail, Notifications, Storage & Scheduler

```python
from velora import Cache, Job, Mail, Queue, Schedule, Storage

class SendDigestJob(Job):
    def handle(self, app=None):
        app.make("mail").to(self.email).send(DigestMail())

SendDigestJob.dispatch(email="taylor@velora.dev")
Queue.drain()

Cache.remember("stats", 300, lambda: compute_stats())
Cache.lock("billing", 30).block(5, lambda: run_billing())
Storage.disk("local").put("exports/report.csv", csv_data)
Schedule.call(lambda _a: cleanup(), "cleanup").daily_at("02:00")
```

---

## Chapter 8: Testing with FastAPI TestClient & Production Deployment

```python
from bootstrap.app import create_application
from velora.testing import TestCase
from app.Models.user import User

v_app, _, _ = create_application()
v_app.make("migrator").run()
client = TestCase(v_app)

user = User.create({"name": "Ada", "email": "ada@velora.dev", "password": "x"})
res = client.acting_as(user).post_json("/api/posts", {
    "title": "Tested via FastAPI TestClient",
    "body": "Full-stack ASGI test with SQLAlchemy and Pydantic.",
})
res.assert_created().assert_json({"data": {"title": "Tested via FastAPI TestClient"}})
```

### Production Commands

```bash
python3 craft.py key:generate
python3 craft.py config:cache
python3 craft.py migrate
uvicorn bootstrap.app:fastapi_app --host 0.0.0.0 --port 8000 --workers 4
```
