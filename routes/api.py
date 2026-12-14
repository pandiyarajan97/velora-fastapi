from velora import Route
from app.Http.Controllers.auth_controller import AuthController
from app.Http.Controllers.post_controller import PostController


def register_api_routes() -> None:
    with Route.group({"prefix": "api", "middleware": ["api"], "tags": ["API"]}):
        Route.post("/auth/register", (AuthController, "register"), tags=["Auth"]).name("api.auth.register")
        Route.post("/auth/login", (AuthController, "login"), tags=["Auth"]).name("api.auth.login")

        Route.get("/posts", (PostController, "index"), tags=["Posts"]).name("posts.index")
        Route.get("/posts/{post}", (PostController, "show"), tags=["Posts"]).name("posts.show")

        with Route.group({"middleware": ["auth:api"]}):
            Route.get("/auth/me", (AuthController, "me"), tags=["Auth"]).name("api.auth.me")
            Route.post("/auth/logout", (AuthController, "logout"), tags=["Auth"]).name("api.auth.logout")
            Route.post("/posts", (PostController, "store"), tags=["Posts"]).name("posts.store")
            Route.match(["PUT", "PATCH"], "/posts/{post}", (PostController, "update"), tags=["Posts"]).name("posts.update")
            Route.delete("/posts/{post}", (PostController, "destroy"), tags=["Posts"]).name("posts.destroy")
