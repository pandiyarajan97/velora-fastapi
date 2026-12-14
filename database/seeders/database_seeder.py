from velora import Hash, Seeder
from app.Models.post import Post, Tag
from app.Models.user import User
import database.factories.factories  # noqa: F401


class DatabaseSeeder(Seeder):
    def run(self):
        admin = User.create({
            "name": "Taylor Otwell",
            "email": "taylor@velora.dev",
            "password": Hash.make("secret123"),
            "role": "admin",
            "is_admin": True,
        })
        tag = Tag.create({"name": "FastAPI", "slug": "fastapi"})
        post = Post.create({
            "user_id": admin.id,
            "title": "Welcome to Velora FastAPI",
            "slug": "welcome-to-velora-fastapi",
            "body": "Laravel ergonomics powered by FastAPI, Uvicorn, Pydantic v2, and SQLAlchemy 2.0.",
            "published": True,
        })
        post.tags.append(tag)
        post.save()
