from alembic import command
from alembic.config import Config
from sqlalchemy import Engine

from app.database import MIGRATIONS_DIR


def alembic_config(connection=None) -> Config:
    """Alembic config without alembic.ini logging.

    With a connection, migrations run over it; without one, env.py connects as
    `alembic upgrade head` does.
    """
    config = Config()
    config.set_main_option("script_location", str(MIGRATIONS_DIR))
    if connection is not None:
        config.attributes["connection"] = connection
    return config


def upgrade(engine: Engine, revision: str = "head") -> None:
    with engine.begin() as connection:
        command.upgrade(alembic_config(connection), revision)


def upgrade_as_the_cli_does(revision: str = "head") -> None:
    command.upgrade(alembic_config(), revision)


def stamp(engine: Engine, revision: str = "head") -> None:
    with engine.begin() as connection:
        command.stamp(alembic_config(connection), revision)
