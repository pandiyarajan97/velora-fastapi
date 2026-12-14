from velora import ServiceProvider
from app.Models.post import Comment, Post, Tag  # noqa: F401
from app.Models.user import User
from app.Policies.post_policy import PostPolicy


class AppServiceProvider(ServiceProvider):
    def register(self) -> None:
        pass

    def boot(self) -> None:
        self.app.make("auth").set_user_model(User)
        gate = self.app.make("gate")
        gate.policy(Post, PostPolicy)
        gate.define("access-admin", lambda user: getattr(user, "role", None) == "admin")
        self.app.make("router").model("post", Post)
