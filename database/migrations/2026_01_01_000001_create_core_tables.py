from velora import Base, Migration
import app.Models.user  # noqa: F401
import app.Models.post  # noqa: F401
import velora.security.auth  # noqa: F401


class CreateCoreTables(Migration):
    def up(self, engine, db):
        Base.metadata.create_all(bind=engine)

    def down(self, engine, db):
        Base.metadata.drop_all(bind=engine)
