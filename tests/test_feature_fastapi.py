import os
import unittest
from bootstrap.app import create_application
from velora.testing import TestCase
from app.Models.user import User


class TestFeatureFastAPI(unittest.TestCase):
    def test_full_stack_fastapi_openapi_auth_crud_policies_and_pydantic_validation(self):
        os.environ["DB_URL"] = "sqlite:///:memory:"
        os.environ["APP_ENV"] = "testing"

        v_app, fa, _ = create_application()
        v_app.make("migrator").run()
        client = TestCase(v_app)

        # 1. Web Jinja2 page & FastAPI OpenAPI /docs
        client.get("/").assert_ok().assert_see("Velora FastAPI Framework")
        client.get("/docs").assert_ok()
        client.get_json("/openapi.json").assert_ok().assert_json_structure(["openapi", "paths"])

        # 2. Register user via Pydantic RegisterRequest
        reg = client.post_json("/api/auth/register", {
            "name": "Taylor Otwell",
            "email": "taylor@example.com",
            "password": "password123",
            "password_confirmation": "password123",
        })
        reg.assert_created().assert_json_structure(["user", "token"])
        token = reg.json("token")

        # 3. Unauthenticated create -> 401
        client.post_json("/api/posts", {"title": "No Auth", "body": "Body content long enough"}).assert_unauthorized()

        # 4. Pydantic validation failure -> 422 Laravel format
        client.with_token(token).post_json("/api/posts", {"title": "Hi", "body": "Short"}).assert_unprocessable().assert_json_validation_errors(["title", "body"])

        # 5. Create post -> 201
        created = client.with_token(token).post_json("/api/posts", {
            "title": "Velora FastAPI Edition",
            "body": "Combining FastAPI performance with Laravel elegance.",
        })
        created.assert_created().assert_json({"data": {"title": "Velora FastAPI Edition"}})
        post_id = created.json("data.id")

        # 6. List posts with eager-loaded author & pagination meta
        listed = client.get_json("/api/posts")
        listed.assert_ok().assert_json_structure(["data", "meta"])
        self.assertEqual(listed.json("data.0.author.name"), "Taylor Otwell")

        # 7. Policy enforcement: non-owner gets 403
        other = User.create({"name": "Bob", "email": "bob@example.com", "password": "x", "role": "member"})
        other_token = v_app.make("auth").issue_token(other)
        client.with_token(other_token).put_json(f"/api/posts/{post_id}", {"title": "Hijacked"}).assert_forbidden()

        # 8. Owner updates & soft-deletes
        client.with_token(token).put_json(f"/api/posts/{post_id}", {"title": "Velora FastAPI 1.0"}).assert_ok().assert_json({"data": {"title": "Velora FastAPI 1.0"}})
        client.with_token(token).delete_json(f"/api/posts/{post_id}").assert_no_content()

        # 9. Soft-deleted post returns 404 via Route Model Binding
        client.get_json(f"/api/posts/{post_id}").assert_not_found()
