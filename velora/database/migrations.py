"""Schema & Migration Runner backed by SQLAlchemy 2.0 DDL & metadata."""

from __future__ import annotations

import importlib.util
from pathlib import Path
from typing import Any

from sqlalchemy import Integer, String, inspect, text
from sqlalchemy.orm import Mapped, mapped_column

from .eloquent import Base


class MigrationRecord(Base):
    __tablename__ = "migrations"
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    migration: Mapped[str] = mapped_column(String(255), nullable=False)
    batch: Mapped[int] = mapped_column(Integer, nullable=False)


class Migration:
    def up(self, engine: Any, db: Any) -> None:
        pass

    def down(self, engine: Any, db: Any) -> None:
        pass


class SchemaManager:
    def __init__(self, db: Any) -> None:
        self.db = db

    def has_table(self, table_name: str) -> bool:
        return inspect(self.db.engine()).has_table(table_name)

    def create_all(self, metadata: Any = None) -> None:
        (metadata or Base.metadata).create_all(bind=self.db.engine())

    def drop_all(self, metadata: Any = None) -> None:
        (metadata or Base.metadata).drop_all(bind=self.db.engine())


class Migrator:
    def __init__(self, db: Any, schema: SchemaManager, migrations_path: str | Path) -> None:
        self.db = db
        self.schema = schema
        self.migrations_path = Path(migrations_path)

    def ensure_repository(self) -> None:
        MigrationRecord.__table__.create(bind=self.db.engine(), checkfirst=True)

    def get_migration_files(self) -> list[tuple[str, Path]]:
        if not self.migrations_path.exists():
            return []
        return [(f.stem, f) for f in sorted(self.migrations_path.glob("*.py")) if not f.name.startswith("__")]

    @staticmethod
    def _load(fp: Path) -> Migration:
        spec = importlib.util.spec_from_file_location(f"velora_fa_mig_{fp.stem}", fp)
        assert spec and spec.loader
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
        for obj in vars(mod).values():
            if isinstance(obj, type) and issubclass(obj, Migration) and obj is not Migration:
                return obj()
        raise RuntimeError(f"No Migration subclass in {fp}")

    def get_ran(self) -> list[dict[str, Any]]:
        self.ensure_repository()
        return self.db.select("SELECT id, migration, batch FROM migrations ORDER BY batch ASC, id ASC")

    def run(self) -> list[str]:
        self.ensure_repository()
        ran = {r["migration"] for r in self.get_ran()}
        pending = [(n, fp) for n, fp in self.get_migration_files() if n not in ran]
        if not pending:
            return []
        next_batch = max((r["batch"] for r in self.get_ran()), default=0) + 1
        executed: list[str] = []
        for name, fp in pending:
            mig = self._load(fp)
            mig.up(self.db.engine(), self.db)
            self.db.execute("INSERT INTO migrations (migration, batch) VALUES (:m, :b)", {"m": name, "b": next_batch})
            executed.append(name)
        return executed

    def rollback(self, steps: int = 1) -> list[str]:
        self.ensure_repository()
        ran = self.get_ran()
        if not ran:
            return []
        max_b = max(r["batch"] for r in ran)
        min_b = max(1, max_b - steps + 1)
        fmap = dict(self.get_migration_files())
        rolled: list[str] = []
        for row in reversed(ran):
            if row["batch"] < min_b:
                continue
            if row["migration"] in fmap:
                self._load(fmap[row["migration"]]).down(self.db.engine(), self.db)
            self.db.execute("DELETE FROM migrations WHERE id = :id", {"id": row["id"]})
            rolled.append(row["migration"])
        return rolled

    def fresh(self) -> list[str]:
        Base.metadata.drop_all(bind=self.db.engine())
        return self.run()

    def status(self) -> list[dict[str, Any]]:
        self.ensure_repository()
        rmap = {r["migration"]: r["batch"] for r in self.get_ran()}
        return [{"migration": n, "ran": n in rmap, "batch": rmap.get(n)} for n, _ in self.get_migration_files()]
