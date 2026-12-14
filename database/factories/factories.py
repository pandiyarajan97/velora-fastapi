from velora import Factory, Hash, Str
from app.Models.post import Post
from app.Models.user import User


class UserFactory(Factory):
    def __init__(self):
        super().__init__(User)

    def definition(self, fake):
        return {
            "name": fake.name(),
            "email": fake.unique_email(),
            "password": Hash.make("password"),
            "role": "member",
            "is_admin": False,
        }

    def admin(self):
        return self.state({"role": "admin", "is_admin": True})


class PostFactory(Factory):
    def __init__(self):
        super().__init__(Post)

    def definition(self, fake):
        title = fake.sentence(5)
        return {
            "user_id": 1,
            "title": title,
            "slug": f"{Str.slug(title)}-{Str.random(5).lower()}",
            "body": fake.paragraph(3),
            "published": True,
        }


User._factory = UserFactory()
Post._factory = PostFactory()
