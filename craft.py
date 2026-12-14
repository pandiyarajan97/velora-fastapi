#!/usr/bin/env python3
"""Craft CLI powered by Typer, Rich, and Uvicorn for Velora FastAPI."""

from __future__ import annotations

import code
import importlib.util
import json
import os
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path

import typer
import uvicorn
from rich.console import Console
from rich.table import Table

ROOT = Path(__file__).resolve().parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from bootstrap.app import create_application
from velora import Encrypter, Str

app_cli = typer.Typer(name="craft", help="Velora FastAPI Craft CLI (Laravel Artisan style)", add_completion=False)
console = Console()


def _boot():
    v_app, fastapi_app, router = create_application(console=True)
    return v_app, fastapi_app, router


@app_cli.command("serve")
def serve(
    host: str = typer.Option("127.0.0.1", help="Bind host"),
    port: int = typer.Option(8000, help="Bind port"),
    reload: bool = typer.Option(False, help="Enable Uvicorn auto-reload"),
):
    """Start the Uvicorn ASGI server (Swagger UI at /docs)."""
    console.print(f"[bold green]Velora FastAPI server running at[/] http://{host}:{port}  (Docs: http://{host}:{port}/docs)")
    uvicorn.run("bootstrap.app:fastapi_app", host=host, port=port, reload=reload, app_dir=str(ROOT))


@app_cli.command("route:list")
def route_list():
    """List all registered FastAPI routes."""
    v_app, _fa, router = _boot()
    table = Table(title="Velora FastAPI Routes")
    table.add_column("Method", style="cyan")
    table.add_column("URI", style="green")
    table.add_column("Name", style="yellow")
    table.add_column("Middleware", style="magenta")
    for r in router.get_routes():
        mws = ", ".join(str(m) for m in r.get_middleware()) or "-"
        table.add_row("|".join(r.methods), r.uri, r.get_name() or "-", mws)
    console.print(table)


@app_cli.command("migrate")
def migrate():
    """Run pending SQLAlchemy migrations."""
    v_app, _, _ = _boot()
    ran = v_app.make("migrator").run()
    if not ran:
        console.print("[yellow]Nothing to migrate.[/]")
    for m in ran:
        console.print(f"[green]Migrated:[/] {m}")


@app_cli.command("migrate:rollback")
def migrate_rollback(step: int = typer.Option(1, help="Number of batches to rollback")):
    """Rollback the last migration batch."""
    v_app, _, _ = _boot()
    for m in v_app.make("migrator").rollback(step):
        console.print(f"[yellow]Rolled back:[/] {m}")


@app_cli.command("migrate:fresh")
def migrate_fresh(seed: bool = typer.Option(False, help="Run DatabaseSeeder after migrating")):
    """Drop all tables and re-run all migrations."""
    v_app, _, _ = _boot()
    for m in v_app.make("migrator").fresh():
        console.print(f"[green]Migrated:[/] {m}")
    if seed:
        db_seed()


@app_cli.command("migrate:status")
def migrate_status():
    """Show the status of each migration."""
    v_app, _, _ = _boot()
    table = Table(title="Migration Status")
    table.add_column("Migration")
    table.add_column("Status")
    table.add_column("Batch")
    for s in v_app.make("migrator").status():
        table.add_row(s["migration"], "[green]Ran[/]" if s["ran"] else "[yellow]Pending[/]", str(s["batch"] or "-"))
    console.print(table)


@app_cli.command("db:seed")
def db_seed(seeder: str = typer.Option("DatabaseSeeder", help="Seeder class name")):
    """Seed the database with starter records."""
    v_app, _, _ = _boot()
    fp = v_app.database_path(f"seeders/{Str.snake(seeder)}.py")
    spec = importlib.util.spec_from_file_location("velora_fa_seeder", fp)
    assert spec and spec.loader
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    getattr(mod, seeder)(v_app).run()
    console.print(f"[green]Database seeded:[/] {seeder}")


@app_cli.command("key:generate")
def key_generate():
    """Generate a fresh APP_KEY in .env."""
    v_app, _, _ = _boot()
    key = Encrypter.generate_key()
    env_file = v_app.base_path(".env")
    if env_file.exists():
        lines = env_file.read_text(encoding="utf-8").splitlines()
        out = [f"APP_KEY={key}" if l.startswith("APP_KEY=") else l for l in lines]
        env_file.write_text("\n".join(out) + "\n", encoding="utf-8")
    console.print(f"[green]APP_KEY set:[/] {key}")


@app_cli.command("config:cache")
def config_cache():
    """Cache configuration JSON for production."""
    v_app, _, _ = _boot()
    cf = v_app.storage_path("framework/cache/config.json")
    cf.parent.mkdir(parents=True, exist_ok=True)
    cf.write_text(json.dumps(v_app.make("config").all(), indent=2, default=str), encoding="utf-8")
    console.print("[green]Configuration cached![/]")


@app_cli.command("config:clear")
def config_clear():
    """Remove cached configuration file."""
    v_app, _, _ = _boot()
    v_app.storage_path("framework/cache/config.json").unlink(missing_ok=True)
    console.print("[green]Configuration cache cleared![/]")


@app_cli.command("down")
def down(message: str = "Service Unavailable", retry: int = 60, secret: str = ""):
    """Put the application into maintenance mode."""
    v_app, _, _ = _boot()
    df = v_app.storage_path("framework/down")
    df.parent.mkdir(parents=True, exist_ok=True)
    df.write_text(json.dumps({"message": message, "retry": retry, "secret": secret or None}), encoding="utf-8")
    console.print("[yellow]Application is now in maintenance mode.[/]")


@app_cli.command("up")
def up():
    """Bring the application out of maintenance mode."""
    v_app, _, _ = _boot()
    v_app.storage_path("framework/down").unlink(missing_ok=True)
    console.print("[green]Application is now live.[/]")


@app_cli.command("queue:work")
def queue_work(queue: str = "default"):
    """Process queued jobs."""
    v_app, _, _ = _boot()
    cnt = v_app.make("queue").drain(queue)
    console.print(f"[green]Processed {cnt} job(s).[/]")


@app_cli.command("schedule:run")
def schedule_run():
    """Run scheduled tasks."""
    v_app, _, _ = _boot()
    ran = v_app.make("schedule").run_due()
    console.print(f"[green]Ran tasks:[/] {', '.join(ran)}" if ran else "No scheduled tasks due.")


@app_cli.command("tinker")
def tinker():
    """Launch interactive Python REPL with app context."""
    v_app, fa, _ = _boot()
    code.interact(
        banner="Velora FastAPI Tinker REPL (app, fastapi, DB, Schema, Auth, Cache)",
        local={"app": v_app, "fastapi": fa, "DB": v_app.make("db"), "Schema": v_app.make("schema"), "Auth": v_app.make("auth"), "Cache": v_app.make("cache")},
    )


@app_cli.command("test")
def run_tests():
    """Run the application test suite."""
    res = subprocess.run([sys.executable, "-m", "unittest", "discover", "-s", "tests", "-v"], cwd=ROOT)
    raise typer.Exit(code=res.returncode)


@app_cli.command("make:model")
def make_model(name: str):
    """Generate a SQLAlchemy Eloquent Model."""
    target = ROOT / "app/Models" / f"{Str.snake(name)}.py"
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(
        f"from sqlalchemy import Integer\nfrom sqlalchemy.orm import Mapped, mapped_column\nfrom velora import Model, TimestampMixin\n\n\n"
        f"class {name}(Model, TimestampMixin):\n    __tablename__ = '{Str.snake(Str.plural(name))}'\n"
        f"    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)\n\n{name}.register_model()\n",
        encoding="utf-8",
    )
    console.print(f"[green]Created:[/] {target.relative_to(ROOT)}")


@app_cli.command("make:controller")
def make_controller(name: str):
    """Generate a FastAPI Controller class."""
    target = ROOT / "app/Http/Controllers" / f"{Str.snake(name)}.py"
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(
        f"class {name}:\n    async def index(self, request):\n        return {{'message': '{name}@index'}}\n",
        encoding="utf-8",
    )
    console.print(f"[green]Created:[/] {target.relative_to(ROOT)}")


@app_cli.command("make:request")
def make_request(name: str):
    """Generate a Pydantic FormRequest class."""
    target = ROOT / "app/Http/Requests" / f"{Str.snake(name)}.py"
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(
        f"from velora import FormRequest\n\n\nclass {name}(FormRequest):\n    def authorize(self, request, user) -> bool:\n        return True\n",
        encoding="utf-8",
    )
    console.print(f"[green]Created:[/] {target.relative_to(ROOT)}")


@app_cli.command("make:migration")
def make_migration(name: str):
    """Generate a SQLAlchemy migration file."""
    ts = datetime.now(timezone.utc).strftime("%Y%m%d%H%M%S")
    target = ROOT / "database/migrations" / f"{ts}_{Str.snake(name)}.py"
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(
        f"from velora import Base, Migration\n\n\nclass {Str.studly(name)}(Migration):\n"
        f"    def up(self, engine, db):\n        Base.metadata.create_all(bind=engine)\n\n"
        f"    def down(self, engine, db):\n        pass\n",
        encoding="utf-8",
    )
    console.print(f"[green]Created Migration:[/] {target.name}")


if __name__ == "__main__":
    app_cli()
