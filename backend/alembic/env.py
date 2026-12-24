"""Alembic environment: uses the app's settings and schema."""
import sys
from logging.config import fileConfig
from pathlib import Path

from alembic import context
from sqlalchemy import create_engine

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))   # backend/

from app.config import settings  # noqa: E402
from app.models import metadata  # noqa: E402

config = context.config
if config.config_file_name and not config.attributes.get("skip_logging"):
    fileConfig(config.config_file_name, disable_existing_loggers=False)


def url() -> str:
    return config.get_main_option("sqlalchemy.url") or settings().db_url


def run_offline() -> None:
    context.configure(url=url(), target_metadata=metadata, literal_binds=True, render_as_batch=True)
    with context.begin_transaction():
        context.run_migrations()


def run_online() -> None:
    engine = create_engine(url())
    with engine.connect() as con:
        # render_as_batch lets later migrations alter columns on SQLite too
        context.configure(connection=con, target_metadata=metadata, render_as_batch=True)
        with context.begin_transaction():
            context.run_migrations()
    engine.dispose()


if context.is_offline_mode():
    run_offline()
else:
    run_online()
