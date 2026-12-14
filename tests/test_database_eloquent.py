import unittest
from pathlib import Path
from velora import Application, ConfigRepository, Model, VeloraServiceProvider
from app.Models.post import Comment, Post, Tag
from app.Models.user import User
from database.seeders.database_seeder import DatabaseSeeder


def boot_sa_app():
    root = Path(__file__).resolve().parent.parent
    app = Application(root)
    app.instance("config", ConfigRepository({
        "app": {"env": "testing", "key": "base64:dGhpc2lzYTMyYnl0ZXNlY3JldGtleWZvcnZlbG9yYSE="},
        "database": {"default": "sqlite", "connections": {"sqlite": {"url": "sqlite:///:memory:", "echo": False}}},
    }))
    prov = VeloraServiceProvider(app)
    prov.register()
    prov.boot()
    app.make("migrator").run()
    return app


class TestDatabaseEloquent(unittest.TestCase):
    def test_migrator_seeder_factories_relations_soft_deletes_and_observers(self):
        app = boot_sa_app()
        migrator = app.make("migrator")
        self.assertTrue(app.make("schema").has_table("users"))
        self.assertTrue(app.make("schema").has_table("posts"))
        self.assertTrue(all(s["ran"] for s in migrator.status()))

        events = []
        Post.observe({"creating": lambda _m: events.append("creating"), "created": lambda _m: events.append("created")})

        DatabaseSeeder(app).run()
        self.assertEqual(User.count(), 1)
        self.assertEqual(Post.count(), 1)
        self.assertEqual(events, ["creating", "created"])

        admins = User.factory(2).admin().create()
        self.assertEqual(admins.count(), 2)
        self.assertTrue(admins.first().is_admin)

        pub = Post.with_relations("author", "tags").published().get()
        self.assertEqual(pub.count(), 1)
        self.assertEqual(pub.first().author.name, "Taylor Otwell")
        self.assertEqual(pub.first().tags[0].name, "FastAPI")

        post = pub.first()
        post.update(title="Updated Title")
        self.assertEqual(Post.find(post.id).title, "Updated Title")

        # Soft Delete & Restore
        post.delete()
        self.assertIsNone(Post.find(post.id))
        self.assertIsNotNone(Post.with_trashed().where("id", post.id).first())
        post.restore()
        self.assertIsNotNone(Post.find(post.id))

        # Pagination
        page = Post.paginate(per_page=1, page=1)
        self.assertEqual(page["meta"]["total"], 1)
        self.assertEqual(page["data"].count(), 1)
