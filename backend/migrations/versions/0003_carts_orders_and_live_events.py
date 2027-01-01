"""carts orders and live events"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

from app.rls import APP_ROLE, protect

revision = "0003"
down_revision = "0002"


def upgrade() -> None:
    op.create_table(
        "worker_heartbeats",
        sa.Column("name", sa.Text(), nullable=False),
        sa.Column("beat_at", sa.DateTime(timezone=True), nullable=False),
        sa.PrimaryKeyConstraint("name", name=op.f("pk_worker_heartbeats")),
    )
    op.create_table(
        "tenant_counters",
        sa.Column("tenant_id", sa.Uuid(), nullable=False),
        sa.Column("event_seq", sa.BigInteger(), server_default="0", nullable=False),
        sa.Column("order_number", sa.Integer(), server_default="0", nullable=False),
        sa.ForeignKeyConstraint(
            ["tenant_id"],
            ["tenants.id"],
            name=op.f("fk_tenant_counters_tenant_id"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("tenant_id", name=op.f("pk_tenant_counters")),
    )
    op.create_table(
        "stream_events",
        sa.Column("tenant_id", sa.Uuid(), nullable=False),
        sa.Column("seq", sa.BigInteger(), autoincrement=False, nullable=False),
        sa.Column("kind", sa.Text(), nullable=False),
        sa.Column("order_id", sa.Uuid(), nullable=True),
        sa.Column("table_session_id", sa.Uuid(), nullable=True),
        sa.Column(
            "at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id", "table_session_id"],
            ["table_sessions.tenant_id", "table_sessions.id"],
            name=op.f("fk_stream_events_tenant_id_table_session_id"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id"],
            ["tenants.id"],
            name=op.f("fk_stream_events_tenant_id"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("tenant_id", "seq", name=op.f("pk_stream_events")),
    )
    op.create_index(
        op.f("ix_stream_events_tenant_id_at"), "stream_events", ["tenant_id", "at"], unique=False
    )
    op.create_index(
        op.f("ix_stream_events_tenant_id_table_session_id"),
        "stream_events",
        ["tenant_id", "table_session_id"],
        unique=False,
    )
    op.create_table(
        "carts",
        sa.Column("diner_session_id", sa.Uuid(), nullable=False),
        sa.Column("version", sa.Integer(), server_default="1", nullable=False),
        sa.Column("submitted_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("tenant_id", sa.Uuid(), nullable=False),
        sa.Column("id", sa.Uuid(), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id", "diner_session_id"],
            ["diner_sessions.tenant_id", "diner_sessions.id"],
            name=op.f("fk_carts_tenant_id_diner_session_id"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id"], ["tenants.id"], name=op.f("fk_carts_tenant_id"), ondelete="CASCADE"
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_carts")),
        sa.UniqueConstraint("tenant_id", "id", name=op.f("uq_carts_tenant_id_id")),
    )
    op.create_index(
        "uq_carts_one_open",
        "carts",
        ["tenant_id", "diner_session_id"],
        unique=True,
        postgresql_where=sa.text("submitted_at IS NULL"),
    )
    op.create_table(
        "cart_items",
        sa.Column("cart_id", sa.Uuid(), nullable=False),
        sa.Column("menu_item_id", sa.Uuid(), nullable=False),
        sa.Column("quantity", sa.Integer(), nullable=False),
        sa.Column("option_ids", sa.ARRAY(sa.Uuid()), nullable=False),
        sa.Column("tenant_id", sa.Uuid(), nullable=False),
        sa.Column("id", sa.Uuid(), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint("quantity BETWEEN 1 AND 50", name=op.f("ck_cart_items_quantity_range")),
        sa.ForeignKeyConstraint(
            ["tenant_id", "cart_id"],
            ["carts.tenant_id", "carts.id"],
            name=op.f("fk_cart_items_tenant_id_cart_id"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id", "menu_item_id"],
            ["menu_items.tenant_id", "menu_items.id"],
            name=op.f("fk_cart_items_tenant_id_menu_item_id"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id"], ["tenants.id"], name=op.f("fk_cart_items_tenant_id"), ondelete="CASCADE"
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_cart_items")),
        sa.UniqueConstraint(
            "tenant_id",
            "cart_id",
            "menu_item_id",
            "option_ids",
            name=op.f("uq_cart_items_tenant_id_cart_id_menu_item_id_option_ids"),
        ),
    )
    op.create_index(
        op.f("ix_cart_items_tenant_id_menu_item_id"),
        "cart_items",
        ["tenant_id", "menu_item_id"],
        unique=False,
    )
    op.create_table(
        "orders",
        sa.Column("table_session_id", sa.Uuid(), nullable=False),
        sa.Column("diner_session_id", sa.Uuid(), nullable=False),
        sa.Column("cart_id", sa.Uuid(), nullable=False),
        sa.Column("cart_version", sa.Integer(), nullable=False),
        sa.Column("number", sa.Integer(), nullable=False),
        sa.Column("round", sa.Integer(), nullable=False),
        sa.Column("state", sa.Text(), server_default="awaiting_staff", nullable=False),
        sa.Column("close_reason", sa.Text(), nullable=True),
        sa.Column("flags", sa.ARRAY(sa.Text()), server_default=sa.text("'{}'"), nullable=False),
        sa.Column("item_count", sa.Integer(), nullable=False),
        sa.Column("subtotal_paise", sa.Integer(), nullable=False),
        sa.Column("cgst_paise", sa.Integer(), nullable=False),
        sa.Column("sgst_paise", sa.Integer(), nullable=False),
        sa.Column("round_off_paise", sa.Integer(), nullable=False),
        sa.Column("total_paise", sa.Integer(), nullable=False),
        sa.Column(
            "submitted_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("acknowledged_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column(
            "state_changed_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column("tenant_id", sa.Uuid(), nullable=False),
        sa.Column("id", sa.Uuid(), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.CheckConstraint(
            "(state IN ('rejected','cancelled')) = (close_reason IS NOT NULL)",
            name=op.f("ck_orders_closed_has_reason"),
        ),
        sa.CheckConstraint(
            "state IN ('awaiting_staff','accepted','preparing','ready','served','rejected','cancelled')",
            name=op.f("ck_orders_state_known"),
        ),
        sa.CheckConstraint(
            "total_paise = subtotal_paise + cgst_paise + sgst_paise + round_off_paise",
            name=op.f("ck_orders_total_adds_up"),
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id", "cart_id"],
            ["carts.tenant_id", "carts.id"],
            name=op.f("fk_orders_tenant_id_cart_id"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id", "diner_session_id"],
            ["diner_sessions.tenant_id", "diner_sessions.id"],
            name=op.f("fk_orders_tenant_id_diner_session_id"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id", "table_session_id"],
            ["table_sessions.tenant_id", "table_sessions.id"],
            name=op.f("fk_orders_tenant_id_table_session_id"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id"], ["tenants.id"], name=op.f("fk_orders_tenant_id"), ondelete="CASCADE"
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_orders")),
        sa.UniqueConstraint(
            "tenant_id",
            "cart_id",
            "cart_version",
            name=op.f("uq_orders_tenant_id_cart_id_cart_version"),
        ),
        sa.UniqueConstraint("tenant_id", "id", name=op.f("uq_orders_tenant_id_id")),
        sa.UniqueConstraint("tenant_id", "number", name=op.f("uq_orders_tenant_id_number")),
        sa.UniqueConstraint(
            "tenant_id",
            "table_session_id",
            "round",
            name=op.f("uq_orders_tenant_id_table_session_id_round"),
        ),
    )
    op.create_index(
        op.f("ix_orders_tenant_id_diner_session_id"),
        "orders",
        ["tenant_id", "diner_session_id"],
        unique=False,
    )
    op.create_index(
        op.f("ix_orders_tenant_id_state_submitted_at"),
        "orders",
        ["tenant_id", "state", "submitted_at"],
        unique=False,
    )
    op.create_table(
        "order_events",
        sa.Column("order_id", sa.Uuid(), nullable=False),
        sa.Column(
            "at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False
        ),
        sa.Column("actor_type", sa.Text(), nullable=False),
        sa.Column("actor_id", sa.Uuid(), nullable=True),
        sa.Column("from_state", sa.Text(), nullable=True),
        sa.Column("to_state", sa.Text(), nullable=False),
        sa.Column("reason", sa.Text(), nullable=True),
        sa.Column("tenant_id", sa.Uuid(), nullable=False),
        sa.Column("id", sa.Uuid(), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.ForeignKeyConstraint(
            ["tenant_id", "order_id"],
            ["orders.tenant_id", "orders.id"],
            name=op.f("fk_order_events_tenant_id_order_id"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id"],
            ["tenants.id"],
            name=op.f("fk_order_events_tenant_id"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_order_events")),
    )
    op.create_index(
        op.f("ix_order_events_tenant_id_order_id_at"),
        "order_events",
        ["tenant_id", "order_id", "at"],
        unique=False,
    )
    op.create_table(
        "order_items",
        sa.Column("order_id", sa.Uuid(), nullable=False),
        sa.Column("menu_item_id", sa.Uuid(), nullable=False),
        sa.Column("position", sa.Integer(), nullable=False),
        sa.Column("name_en", sa.Text(), nullable=False),
        sa.Column("name_hi", sa.Text(), nullable=False),
        sa.Column("diet", sa.Text(), nullable=False),
        sa.Column("options", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("unit_price_paise", sa.Integer(), nullable=False),
        sa.Column("quantity", sa.Integer(), nullable=False),
        sa.Column("line_total_paise", sa.Integer(), nullable=False),
        sa.Column("tax_rate_bp", sa.Integer(), nullable=False),
        sa.Column("tenant_id", sa.Uuid(), nullable=False),
        sa.Column("id", sa.Uuid(), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.CheckConstraint(
            "line_total_paise = unit_price_paise * quantity",
            name=op.f("ck_order_items_line_adds_up"),
        ),
        sa.CheckConstraint("quantity > 0", name=op.f("ck_order_items_quantity_positive")),
        sa.ForeignKeyConstraint(
            ["tenant_id", "menu_item_id"],
            ["menu_items.tenant_id", "menu_items.id"],
            name=op.f("fk_order_items_tenant_id_menu_item_id"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id", "order_id"],
            ["orders.tenant_id", "orders.id"],
            name=op.f("fk_order_items_tenant_id_order_id"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id"], ["tenants.id"], name=op.f("fk_order_items_tenant_id"), ondelete="CASCADE"
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_order_items")),
    )
    op.create_index(
        op.f("ix_order_items_tenant_id_menu_item_id"),
        "order_items",
        ["tenant_id", "menu_item_id"],
        unique=False,
    )
    op.create_index(
        op.f("ix_order_items_tenant_id_order_id_position"),
        "order_items",
        ["tenant_id", "order_id", "position"],
        unique=False,
    )
    op.add_column(
        "tenants", sa.Column("accept_timeout_s", sa.Integer(), server_default="300", nullable=False)
    )
    op.add_column(
        "tenants", sa.Column("flag_items", sa.Integer(), server_default="20", nullable=False)
    )
    op.add_column(
        "tenants",
        sa.Column("flag_value_paise", sa.Integer(), server_default="500000", nullable=False),
    )
    for table, grants in {
        "carts": "SELECT, INSERT, UPDATE",
        "cart_items": "SELECT, INSERT, UPDATE, DELETE",
        "orders": "SELECT, INSERT, UPDATE",
        "order_items": "SELECT, INSERT",  # snapshots: never edited
        "order_events": "SELECT, INSERT",  # append-only
        "tenant_counters": "SELECT, UPDATE",
        "stream_events": "SELECT, INSERT, DELETE",
    }.items():
        for statement in protect(table, grants=grants):
            op.execute(statement)
    op.execute(f"GRANT DELETE ON idempotency_keys TO {APP_ROLE}")
    op.execute(
        f"GRANT UPDATE (accept_timeout_s, flag_items, flag_value_paise) ON tenants TO {APP_ROLE}"
    )
    # No tenant data in this one, only "the worker was alive at".
    op.execute(f"GRANT SELECT, INSERT, UPDATE ON worker_heartbeats TO {APP_ROLE}")
    # Restaurants that existed before this migration. The owner role is bound by row-level
    # security too, so each row is added as its own tenant.
    op.execute(
        """
        DO $$
        DECLARE t uuid;
        BEGIN
            FOR t IN SELECT tenant_id FROM tenant_directory LOOP
                PERFORM set_config('app.tenant_id', t::text, true);
                INSERT INTO tenant_counters (tenant_id) VALUES (t);
            END LOOP;
            PERFORM set_config('app.tenant_id', '', true);
        END $$
        """
    )


def downgrade() -> None:
    op.drop_column("tenants", "flag_value_paise")
    op.drop_column("tenants", "flag_items")
    op.drop_column("tenants", "accept_timeout_s")
    op.drop_index(op.f("ix_order_items_tenant_id_order_id_position"), table_name="order_items")
    op.drop_index(op.f("ix_order_items_tenant_id_menu_item_id"), table_name="order_items")
    op.drop_table("order_items")
    op.drop_index(op.f("ix_order_events_tenant_id_order_id_at"), table_name="order_events")
    op.drop_table("order_events")
    op.drop_index(op.f("ix_orders_tenant_id_state_submitted_at"), table_name="orders")
    op.drop_index(op.f("ix_orders_tenant_id_diner_session_id"), table_name="orders")
    op.drop_table("orders")
    op.drop_index(op.f("ix_cart_items_tenant_id_menu_item_id"), table_name="cart_items")
    op.drop_table("cart_items")
    op.drop_index(
        "uq_carts_one_open", table_name="carts", postgresql_where=sa.text("submitted_at IS NULL")
    )
    op.drop_table("carts")
    op.drop_index(op.f("ix_stream_events_tenant_id_table_session_id"), table_name="stream_events")
    op.drop_index(op.f("ix_stream_events_tenant_id_at"), table_name="stream_events")
    op.drop_table("stream_events")
    op.drop_table("tenant_counters")
    op.drop_table("worker_heartbeats")
    op.execute(f"REVOKE DELETE ON idempotency_keys FROM {APP_ROLE}")
