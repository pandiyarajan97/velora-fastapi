import unittest
from pathlib import Path
from velora import (
    Application, Cache, ConfigRepository, Container, Facade,
    Job, Mailable, NotificationBase, ServiceProvider, VeloraServiceProvider,
)


class TestContainerAndServices(unittest.TestCase):
    def test_ioc_autowiring_contextual_and_scoped(self):
        c = Container()

        class Repo:
            pass

        class Service:
            def __init__(self, repo: Repo):
                self.repo = repo

        self.assertIsInstance(c.make(Service).repo, Repo)

        class S3: kind = "s3"
        class Local: kind = "local"
        class ReportCtrl:
            inject = ["Disk"]
            def __init__(self, d): self.disk = d
        class BackupCtrl:
            inject = ["Disk"]
            def __init__(self, d): self.disk = d

        c.when(ReportCtrl).needs("Disk").give(S3)
        c.when(BackupCtrl).needs("Disk").give(Local)
        self.assertEqual(c.make(ReportCtrl).disk.kind, "s3")
        self.assertEqual(c.make(BackupCtrl).disk.kind, "local")

        seq = {"n": 0}
        def make_req():
            seq["n"] += 1
            return {"id": seq["n"]}
        c.scoped("req", make_req)
        with c.scope():
            a = c.make("req")
            b = c.make("req")
            self.assertIs(a, b)
        with c.scope():
            d = c.make("req")
            self.assertNotEqual(a["id"], d["id"])

    def test_bcrypt_fernet_cache_queue_mail_storage(self):
        app = Application(Path(__file__).resolve().parent.parent)
        app.instance("config", ConfigRepository({
            "app": {"env": "testing", "key": "base64:dGhpc2lzYTMyYnl0ZXNlY3JldGtleWZvcnZlbG9yYSE="},
            "filesystems": {"default": "memory"},
            "logging": {"default": "null", "channels": {"null": {"driver": "null"}}},
        }))
        VeloraServiceProvider(app).register()

        h = app.make("hash")
        pw = h.make("secret123")
        self.assertTrue(h.check("secret123", pw))
        self.assertFalse(h.check("wrong", pw))

        crypt = app.make("encrypter")
        tok = crypt.encrypt({"user_id": 1})
        self.assertEqual(crypt.decrypt(tok), {"user_id": 1})
        with self.assertRaises(ValueError):
            crypt.decrypt(tok[:-4] + "XXXX")

        cache = app.make("cache")
        self.assertEqual(cache.remember("k", 60, lambda: 42), 42)
        self.assertTrue(cache.lock("job", 10).acquire())
        self.assertFalse(cache.lock("job", 10).acquire())

        done = []
        class EmailJob(Job):
            def handle(self, _app=None): done.append(self.id)
        app.make("queue").push(EmailJob(id=99))
        app.make("queue").drain()
        self.assertEqual(done, [99])

        class WelcomeMail(Mailable):
            def build(self): self.subject("Hi").html("<p>Hello</p>")
        mail = app.make("mail").fake()
        mail.to("a@b.com").send(WelcomeMail())
        mail.assert_sent(WelcomeMail)

        fs = app.make("filesystem")
        fs.put("hello.txt", "Velora FastAPI")
        self.assertEqual(fs.get("hello.txt"), "Velora FastAPI")
