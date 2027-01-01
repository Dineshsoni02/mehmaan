from __future__ import annotations

from alembic import context
from sqlalchemy import create_engine, pool, text

from app.config import MigrationSettings, sqlalchemy_url
from app.models import Base

# Alembic runs as the table owner, which the API and worker never do.
url = sqlalchemy_url(MigrationSettings().owner_database_url.get_secret_value())

if context.is_offline_mode():
    context.configure(url=url, target_metadata=Base.metadata, literal_binds=True)
    with context.begin_transaction():
        context.run_migrations()
else:
    engine = create_engine(url, poolclass=pool.NullPool)
    with engine.connect() as connection:
        context.configure(connection=connection, target_metadata=Base.metadata)
        with context.begin_transaction():
            # Two migrations started together take turns instead of racing.
            connection.execute(text("SELECT pg_advisory_xact_lock(7221001)"))
            context.run_migrations()
