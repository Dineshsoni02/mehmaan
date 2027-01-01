"""approvals and bookings"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

from app.rls import APP_ROLE, protect

revision = "0005"
down_revision = "0004"

MEMORY_TABLES = ("checkpoints", "checkpoint_blobs", "checkpoint_writes")


def own_threads(*owners: str) -> None:
    """A saved step belongs to the row that names its thread. The owners' tables have
    row-level security themselves, which makes this a tenant check."""
    for name in MEMORY_TABLES:
        check = " OR ".join(
            f"EXISTS (SELECT 1 FROM public.{t} o WHERE o.thread_id::text = {name}.thread_id)"
            for t in owners
        )
        table = f"assistant_memory.{name}"
        op.execute(f"DROP POLICY own_thread ON {table}")
        op.execute(f"CREATE POLICY own_thread ON {table} USING ({check}) WITH CHECK ({check})")


def upgrade() -> None:
    # For `no_double_booking`, which compares plain columns and a time range in one index.
    # A trusted extension: the owner of the database may create it.
    op.execute("CREATE EXTENSION IF NOT EXISTS btree_gist")
    op.create_table(
        "bookings",
        sa.Column("dining_table_id", sa.Uuid(), nullable=True),
        sa.Column("party_size", sa.Integer(), nullable=False),
        sa.Column("starts_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("ends_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("status", sa.Text(), server_default="requested", nullable=False),
        sa.Column("name_sealed", sa.LargeBinary(), nullable=False),
        sa.Column("phone_sealed", sa.LargeBinary(), nullable=False),
        sa.Column("phone_hash", sa.LargeBinary(), nullable=False),
        sa.Column("token_hash", sa.LargeBinary(), nullable=False),
        sa.Column("lang", sa.Text(), server_default="en", nullable=False),
        sa.Column("decided_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("decided_by", sa.Uuid(), nullable=True),
        sa.Column("tenant_id", sa.Uuid(), nullable=False),
        sa.Column("id", sa.Uuid(), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        postgresql.ExcludeConstraint(
            (sa.column("tenant_id"), "="),
            (sa.column("dining_table_id"), "="),
            (sa.text("tstzrange(starts_at, ends_at)"), "&&"),
            where=sa.text("status IN ('requested','confirmed') AND dining_table_id IS NOT NULL"),
            using="gist",
            name="no_double_booking",
        ),
        sa.CheckConstraint(
            "status IN ('requested','confirmed','declined','cancelled','expired')",
            name=op.f("ck_bookings_status_known"),
        ),
        sa.CheckConstraint("ends_at > starts_at", name=op.f("ck_bookings_ends_after_start")),
        sa.CheckConstraint("party_size BETWEEN 1 AND 50", name=op.f("ck_bookings_party_range")),
        sa.ForeignKeyConstraint(
            ["tenant_id", "dining_table_id"],
            ["dining_tables.tenant_id", "dining_tables.id"],
            name=op.f("fk_bookings_tenant_id_dining_table_id"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id"], ["tenants.id"], name=op.f("fk_bookings_tenant_id"), ondelete="CASCADE"
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_bookings")),
        sa.UniqueConstraint("token_hash", name=op.f("uq_bookings_token_hash")),
    )
    op.create_index(
        op.f("ix_bookings_tenant_id_dining_table_id"),
        "bookings",
        ["tenant_id", "dining_table_id"],
        unique=False,
    )
    op.create_index(
        op.f("ix_bookings_tenant_id_phone_hash"),
        "bookings",
        ["tenant_id", "phone_hash"],
        unique=False,
    )
    op.create_index(
        op.f("ix_bookings_tenant_id_starts_at"),
        "bookings",
        ["tenant_id", "starts_at"],
        unique=False,
    )
    op.create_table(
        "approvals",
        sa.Column("table_session_id", sa.Uuid(), nullable=False),
        sa.Column("diner_session_id", sa.Uuid(), nullable=False),
        sa.Column("order_id", sa.Uuid(), nullable=True),
        sa.Column("action", sa.Text(), nullable=False),
        sa.Column("args", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("args_hash", sa.LargeBinary(), nullable=False),
        sa.Column("reason", sa.Text(), server_default="", nullable=False),
        sa.Column("source", sa.Text(), nullable=False),
        sa.Column("status", sa.Text(), server_default="pending", nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("decided_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("decided_by", sa.Uuid(), nullable=True),
        sa.Column("outcome", sa.Text(), nullable=True),
        sa.Column("finished_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("thread_id", sa.Uuid(), nullable=True),
        sa.Column("busy_until", sa.DateTime(timezone=True), nullable=True),
        sa.Column("tenant_id", sa.Uuid(), nullable=False),
        sa.Column("id", sa.Uuid(), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint(
            "(status IN ('approved','executed','rejected')) <= (decided_by IS NOT NULL)",
            name=op.f("ck_approvals_decided_by_someone"),
        ),
        sa.CheckConstraint(
            "action IN ('cancel_accepted_order','give_item')",
            name=op.f("ck_approvals_action_known"),
        ),
        sa.CheckConstraint("source IN ('tap','assistant')", name=op.f("ck_approvals_source_known")),
        sa.CheckConstraint(
            "status IN ('pending','approved','executed','rejected','expired','stopped')",
            name=op.f("ck_approvals_status_known"),
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id", "diner_session_id"],
            ["diner_sessions.tenant_id", "diner_sessions.id"],
            name=op.f("fk_approvals_tenant_id_diner_session_id"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id", "order_id"],
            ["orders.tenant_id", "orders.id"],
            name=op.f("fk_approvals_tenant_id_order_id"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id", "table_session_id"],
            ["table_sessions.tenant_id", "table_sessions.id"],
            name=op.f("fk_approvals_tenant_id_table_session_id"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id"], ["tenants.id"], name=op.f("fk_approvals_tenant_id"), ondelete="CASCADE"
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_approvals")),
        sa.UniqueConstraint("thread_id", name=op.f("uq_approvals_thread_id")),
    )
    op.create_index(
        op.f("ix_approvals_tenant_id_diner_session_id"),
        "approvals",
        ["tenant_id", "diner_session_id"],
        unique=False,
    )
    op.create_index(
        op.f("ix_approvals_tenant_id_order_id"),
        "approvals",
        ["tenant_id", "order_id"],
        unique=False,
    )
    op.create_index(
        "ix_approvals_unfinished",
        "approvals",
        ["tenant_id", "expires_at"],
        unique=False,
        postgresql_where=sa.text("finished_at IS NULL"),
    )
    op.create_index(
        "uq_approvals_one_open",
        "approvals",
        ["tenant_id", "table_session_id", "action", "order_id"],
        unique=True,
        postgresql_nulls_not_distinct=True,
        postgresql_where=sa.text("status IN ('pending','approved')"),
    )
    op.add_column(
        "tenants",
        sa.Column("approval_timeout_s", sa.Integer(), server_default="600", nullable=False),
    )
    op.add_column(
        "tenants",
        sa.Column("goodwill_limit_paise", sa.Integer(), server_default="0", nullable=False),
    )
    op.add_column(
        "tenants",
        sa.Column(
            "bookings_enabled", sa.Boolean(), server_default=sa.text("false"), nullable=False
        ),
    )
    op.add_column(
        "tenants",
        sa.Column("booking_opens_min", sa.Integer(), server_default="720", nullable=False),
    )
    op.add_column(
        "tenants",
        sa.Column("booking_closes_min", sa.Integer(), server_default="1380", nullable=False),
    )
    op.add_column(
        "tenants",
        sa.Column(
            "booking_closed_weekdays",
            sa.ARRAY(sa.Integer()),
            server_default=sa.text("'{}'"),
            nullable=False,
        ),
    )
    op.add_column(
        "tenants", sa.Column("booking_max_party", sa.Integer(), server_default="8", nullable=False)
    )
    op.add_column(
        "tenants", sa.Column("booking_stay_min", sa.Integer(), server_default="90", nullable=False)
    )
    # Approvals are only removed together with their visit, by `purge_records`.
    for table, grants in (
        ("approvals", "SELECT, INSERT, UPDATE"),
        ("bookings", "SELECT, INSERT, UPDATE, DELETE"),
    ):
        for statement in protect(table, grants=grants):
            op.execute(statement)
    settings = (
        "approval_timeout_s, goodwill_limit_paise, bookings_enabled, booking_opens_min,"
        " booking_closes_min, booking_closed_weekdays, booking_max_party, booking_stay_min"
    )
    op.execute(f"GRANT UPDATE ({settings}) ON tenants TO {APP_ROLE}")
    own_threads("conversations", "approvals")


def downgrade() -> None:
    own_threads("conversations")
    op.drop_column("tenants", "booking_stay_min")
    op.drop_column("tenants", "booking_max_party")
    op.drop_column("tenants", "booking_closed_weekdays")
    op.drop_column("tenants", "booking_closes_min")
    op.drop_column("tenants", "booking_opens_min")
    op.drop_column("tenants", "bookings_enabled")
    op.drop_column("tenants", "goodwill_limit_paise")
    op.drop_column("tenants", "approval_timeout_s")
    op.drop_index(
        "uq_approvals_one_open",
        table_name="approvals",
        postgresql_nulls_not_distinct=True,
        postgresql_where=sa.text("status IN ('pending','approved')"),
    )
    op.drop_index(
        "ix_approvals_unfinished",
        table_name="approvals",
        postgresql_where=sa.text("finished_at IS NULL"),
    )
    op.drop_index(op.f("ix_approvals_tenant_id_order_id"), table_name="approvals")
    op.drop_index(op.f("ix_approvals_tenant_id_diner_session_id"), table_name="approvals")
    op.drop_table("approvals")
    op.drop_index(op.f("ix_bookings_tenant_id_starts_at"), table_name="bookings")
    op.drop_index(op.f("ix_bookings_tenant_id_phone_hash"), table_name="bookings")
    op.drop_index(op.f("ix_bookings_tenant_id_dining_table_id"), table_name="bookings")
    op.drop_table("bookings")
