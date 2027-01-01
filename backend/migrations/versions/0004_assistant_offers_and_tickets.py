"""assistant offers and tickets"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op
from langgraph.checkpoint.postgres.base import MIGRATIONS
from pgvector.sqlalchemy import Vector
from sqlalchemy.dialects import postgresql

from app.rls import APP_ROLE, protect

revision = "0004"
down_revision = "0003"

# LangGraph's own tables, apart from ours. It would make them itself as whoever connects,
# but the app's role may not own tables. `test_memory_tables_match_the_library` notices when
# a new library version wants more steps than these.
MEMORY_STEPS = 10
MEMORY_TABLES = ("checkpoints", "checkpoint_blobs", "checkpoint_writes")

TOTAL = "total_paise = subtotal_paise{} + cgst_paise + sgst_paise + round_off_paise"


def memory_tables() -> None:
    op.execute("CREATE SCHEMA assistant_memory")
    op.execute("SET LOCAL search_path TO assistant_memory")
    for version, step in enumerate(MIGRATIONS[:MEMORY_STEPS]):
        # CONCURRENTLY cannot run inside a transaction, and these tables are empty.
        op.execute(step.replace("CONCURRENTLY", ""))
        op.execute(f"INSERT INTO checkpoint_migrations (v) VALUES ({version})")
    op.execute("SET LOCAL search_path TO public")
    op.execute(f"GRANT USAGE ON SCHEMA assistant_memory TO {APP_ROLE}")
    for name in MEMORY_TABLES:
        table = f"assistant_memory.{name}"
        # These tables have no tenant column, so a row belongs to whoever owns its thread.
        # `conversations` has row-level security itself, which makes this a tenant check.
        check = (
            "EXISTS (SELECT 1 FROM public.conversations c"
            f" WHERE c.thread_id::text = {name}.thread_id)"
        )
        op.execute(f"ALTER TABLE {table} ENABLE ROW LEVEL SECURITY")
        op.execute(f"ALTER TABLE {table} FORCE ROW LEVEL SECURITY")
        op.execute(f"CREATE POLICY own_thread ON {table} USING ({check}) WITH CHECK ({check})")
        op.execute(f"GRANT SELECT, INSERT, UPDATE, DELETE ON {table} TO {APP_ROLE}")


def upgrade() -> None:
    op.create_table(
        "ai_spend",
        sa.Column("tenant_id", sa.Uuid(), nullable=False),
        sa.Column("day", sa.Date(), nullable=False),
        sa.Column("spent_nano_usd", sa.BigInteger(), server_default="0", nullable=False),
        sa.Column("held_nano_usd", sa.BigInteger(), server_default="0", nullable=False),
        sa.Column("calls", sa.Integer(), server_default="0", nullable=False),
        sa.ForeignKeyConstraint(
            ["tenant_id"], ["tenants.id"], name=op.f("fk_ai_spend_tenant_id"), ondelete="CASCADE"
        ),
        sa.PrimaryKeyConstraint("tenant_id", "day", name=op.f("pk_ai_spend")),
    )
    op.create_table(
        "policies",
        sa.Column("position", sa.Integer(), server_default="0", nullable=False),
        sa.Column("title_en", sa.Text(), nullable=False),
        sa.Column("title_hi", sa.Text(), nullable=False),
        sa.Column("body_en", sa.Text(), nullable=False),
        sa.Column("body_hi", sa.Text(), nullable=False),
        sa.Column("tenant_id", sa.Uuid(), nullable=False),
        sa.Column("id", sa.Uuid(), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.ForeignKeyConstraint(
            ["tenant_id"], ["tenants.id"], name=op.f("fk_policies_tenant_id"), ondelete="CASCADE"
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_policies")),
        sa.UniqueConstraint("tenant_id", "id", name=op.f("uq_policies_tenant_id_id")),
    )
    op.create_index(
        op.f("ix_policies_tenant_id_position"), "policies", ["tenant_id", "position"], unique=False
    )
    op.create_table(
        "offers",
        sa.Column("name_en", sa.Text(), nullable=False),
        sa.Column("name_hi", sa.Text(), nullable=False),
        sa.Column("percent_bp", sa.Integer(), nullable=True),
        sa.Column("amount_paise", sa.Integer(), nullable=True),
        sa.Column("max_discount_paise", sa.Integer(), nullable=True),
        sa.Column("min_subtotal_paise", sa.Integer(), server_default="0", nullable=False),
        sa.Column("category_id", sa.Uuid(), nullable=True),
        sa.Column("starts_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("ends_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("active", sa.Boolean(), server_default=sa.text("true"), nullable=False),
        sa.Column("tenant_id", sa.Uuid(), nullable=False),
        sa.Column("id", sa.Uuid(), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint(
            "(percent_bp IS NULL) <> (amount_paise IS NULL)",
            name=op.f("ck_offers_percent_or_amount"),
        ),
        sa.CheckConstraint("amount_paise > 0", name=op.f("ck_offers_amount_positive")),
        sa.CheckConstraint("ends_at > starts_at", name=op.f("ck_offers_ends_after_start")),
        sa.CheckConstraint("max_discount_paise > 0", name=op.f("ck_offers_max_positive")),
        sa.CheckConstraint("min_subtotal_paise >= 0", name=op.f("ck_offers_minimum_not_negative")),
        sa.CheckConstraint("percent_bp BETWEEN 1 AND 10000", name=op.f("ck_offers_percent_range")),
        sa.ForeignKeyConstraint(
            ["tenant_id", "category_id"],
            ["menu_categories.tenant_id", "menu_categories.id"],
            name=op.f("fk_offers_tenant_id_category_id"),
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id"], ["tenants.id"], name=op.f("fk_offers_tenant_id"), ondelete="CASCADE"
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_offers")),
        sa.UniqueConstraint("tenant_id", "id", name=op.f("uq_offers_tenant_id_id")),
    )
    op.create_index(
        op.f("ix_offers_tenant_id_category_id"),
        "offers",
        ["tenant_id", "category_id"],
        unique=False,
    )
    op.create_table(
        "menu_embeddings",
        sa.Column("tenant_id", sa.Uuid(), nullable=False),
        sa.Column("menu_item_id", sa.Uuid(), nullable=False),
        sa.Column("model", sa.Text(), nullable=False),
        sa.Column("size", sa.Integer(), nullable=False),
        sa.Column("text_hash", sa.LargeBinary(), nullable=False),
        sa.Column("vector", Vector(), nullable=False),
        sa.ForeignKeyConstraint(
            ["tenant_id", "menu_item_id"],
            ["menu_items.tenant_id", "menu_items.id"],
            name=op.f("fk_menu_embeddings_tenant_id_menu_item_id"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id"],
            ["tenants.id"],
            name=op.f("fk_menu_embeddings_tenant_id"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("tenant_id", "menu_item_id", name=op.f("pk_menu_embeddings")),
    )
    op.create_table(
        "conversations",
        sa.Column("diner_session_id", sa.Uuid(), nullable=False),
        sa.Column("table_session_id", sa.Uuid(), nullable=False),
        sa.Column(
            "thread_id", sa.Uuid(), server_default=sa.text("gen_random_uuid()"), nullable=False
        ),
        sa.Column("event_seq", sa.Integer(), server_default="0", nullable=False),
        sa.Column("busy_until", sa.DateTime(timezone=True), nullable=True),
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
            name=op.f("fk_conversations_tenant_id_diner_session_id"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id", "table_session_id"],
            ["table_sessions.tenant_id", "table_sessions.id"],
            name=op.f("fk_conversations_tenant_id_table_session_id"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id"],
            ["tenants.id"],
            name=op.f("fk_conversations_tenant_id"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_conversations")),
        sa.UniqueConstraint(
            "tenant_id",
            "diner_session_id",
            name=op.f("uq_conversations_tenant_id_diner_session_id"),
        ),
        sa.UniqueConstraint("tenant_id", "id", name=op.f("uq_conversations_tenant_id_id")),
        sa.UniqueConstraint("thread_id", name=op.f("uq_conversations_thread_id")),
    )
    op.create_index(
        op.f("ix_conversations_tenant_id_table_session_id"),
        "conversations",
        ["tenant_id", "table_session_id"],
        unique=False,
    )
    op.create_table(
        "tickets",
        sa.Column("table_session_id", sa.Uuid(), nullable=False),
        sa.Column("diner_session_id", sa.Uuid(), nullable=False),
        sa.Column("kind", sa.Text(), nullable=False),
        sa.Column("message", sa.Text(), server_default="", nullable=False),
        sa.Column("closed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("closed_by", sa.Uuid(), nullable=True),
        sa.Column("tenant_id", sa.Uuid(), nullable=False),
        sa.Column("id", sa.Uuid(), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint(
            "kind IN ('person','complaint','refund')", name=op.f("ck_tickets_kind_known")
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id", "diner_session_id"],
            ["diner_sessions.tenant_id", "diner_sessions.id"],
            name=op.f("fk_tickets_tenant_id_diner_session_id"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id", "table_session_id"],
            ["table_sessions.tenant_id", "table_sessions.id"],
            name=op.f("fk_tickets_tenant_id_table_session_id"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id"], ["tenants.id"], name=op.f("fk_tickets_tenant_id"), ondelete="CASCADE"
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_tickets")),
    )
    op.create_index(
        op.f("ix_tickets_tenant_id_diner_session_id"),
        "tickets",
        ["tenant_id", "diner_session_id"],
        unique=False,
    )
    op.create_index(
        op.f("ix_tickets_tenant_id_table_session_id"),
        "tickets",
        ["tenant_id", "table_session_id"],
        unique=False,
    )
    op.create_index(
        "uq_tickets_one_open",
        "tickets",
        ["tenant_id", "diner_session_id", "kind"],
        unique=True,
        postgresql_where=sa.text("closed_at IS NULL"),
    )
    op.create_table(
        "chat_events",
        sa.Column("tenant_id", sa.Uuid(), nullable=False),
        sa.Column("conversation_id", sa.Uuid(), nullable=False),
        sa.Column("seq", sa.Integer(), autoincrement=False, nullable=False),
        sa.Column("kind", sa.Text(), nullable=False),
        sa.Column("data", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column(
            "at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id", "conversation_id"],
            ["conversations.tenant_id", "conversations.id"],
            name=op.f("fk_chat_events_tenant_id_conversation_id"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id"], ["tenants.id"], name=op.f("fk_chat_events_tenant_id"), ondelete="CASCADE"
        ),
        sa.PrimaryKeyConstraint("tenant_id", "conversation_id", "seq", name=op.f("pk_chat_events")),
    )
    op.create_table(
        "chat_turns",
        sa.Column("conversation_id", sa.Uuid(), nullable=False),
        sa.Column("number", sa.Integer(), nullable=False),
        sa.Column("message", sa.Text(), nullable=False),
        sa.Column("lang", sa.Text(), nullable=False),
        sa.Column("state", sa.Text(), server_default="queued", nullable=False),
        sa.Column("started_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("finished_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("skill", sa.Text(), nullable=True),
        sa.Column("error", sa.Text(), nullable=True),
        sa.Column(
            "steps",
            postgresql.JSONB(astext_type=sa.Text()),
            server_default=sa.text("'[]'::jsonb"),
            nullable=False,
        ),
        sa.Column("input_tokens", sa.Integer(), server_default="0", nullable=False),
        sa.Column("output_tokens", sa.Integer(), server_default="0", nullable=False),
        sa.Column("cost_nano_usd", sa.BigInteger(), server_default="0", nullable=False),
        sa.Column("tenant_id", sa.Uuid(), nullable=False),
        sa.Column("id", sa.Uuid(), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint(
            "state IN ('queued','running','done','failed')", name=op.f("ck_chat_turns_state_known")
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id", "conversation_id"],
            ["conversations.tenant_id", "conversations.id"],
            name=op.f("fk_chat_turns_tenant_id_conversation_id"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id"], ["tenants.id"], name=op.f("fk_chat_turns_tenant_id"), ondelete="CASCADE"
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_chat_turns")),
        sa.UniqueConstraint(
            "tenant_id",
            "conversation_id",
            "number",
            name=op.f("uq_chat_turns_tenant_id_conversation_id_number"),
        ),
    )
    op.create_index(
        "ix_chat_turns_open",
        "chat_turns",
        ["tenant_id", "created_at"],
        unique=False,
        postgresql_where=sa.text("state IN ('queued','running')"),
    )
    op.add_column("carts", sa.Column("offer_id", sa.Uuid(), nullable=True))
    op.create_index(
        op.f("ix_carts_tenant_id_offer_id"), "carts", ["tenant_id", "offer_id"], unique=False
    )
    op.create_foreign_key(
        op.f("fk_carts_tenant_id_offer_id"),
        "carts",
        "offers",
        ["tenant_id", "offer_id"],
        ["tenant_id", "id"],
    )
    op.add_column(
        "orders", sa.Column("discount_paise", sa.Integer(), server_default="0", nullable=False)
    )
    op.add_column("orders", sa.Column("offer_name_en", sa.Text(), nullable=True))
    op.add_column("orders", sa.Column("offer_name_hi", sa.Text(), nullable=True))
    op.add_column(
        "tenants",
        sa.Column("ai_enabled", sa.Boolean(), server_default=sa.text("true"), nullable=False),
    )
    op.drop_constraint(op.f("ck_orders_total_adds_up"), "orders", type_="check")
    op.create_check_constraint(
        op.f("ck_orders_total_adds_up"), "orders", TOTAL.format(" - discount_paise")
    )
    op.create_check_constraint(
        op.f("ck_orders_discount_range"), "orders", "discount_paise BETWEEN 0 AND subtotal_paise"
    )
    for table, grants in {
        "offers": "SELECT, INSERT, UPDATE",
        "policies": "SELECT, INSERT, UPDATE, DELETE",
        "menu_embeddings": "SELECT, INSERT, UPDATE, DELETE",
        "conversations": "SELECT, INSERT, UPDATE, DELETE",
        "chat_turns": "SELECT, INSERT, UPDATE",
        "chat_events": "SELECT, INSERT",
        "ai_spend": "SELECT, INSERT, UPDATE",
        "tickets": "SELECT, INSERT, UPDATE",
    }.items():
        for statement in protect(table, grants=grants):
            op.execute(statement)
    op.execute(f"GRANT UPDATE (ai_enabled) ON tenants TO {APP_ROLE}")
    memory_tables()
    # The app may not delete orders or audit entries. This does it for the worker, only for
    # the current restaurant (row-level security binds the owner too) and never for young rows.
    op.execute(
        """
        CREATE FUNCTION purge_records(before timestamptz) RETURNS bigint
        LANGUAGE plpgsql SECURITY DEFINER SET search_path = public AS $$
        DECLARE visits bigint; entries bigint;
        BEGIN
            -- A day less than the shortest setting: two machines' clocks never agree.
            IF before > now() - interval '29 days' THEN
                RAISE EXCEPTION 'young records are never purged';
            END IF;
            DELETE FROM table_sessions WHERE closed_at < before;
            GET DIAGNOSTICS visits = ROW_COUNT;
            DELETE FROM audit_log WHERE at < before;
            GET DIAGNOSTICS entries = ROW_COUNT;
            RETURN visits + entries;
        END $$
        """
    )
    op.execute("REVOKE ALL ON FUNCTION purge_records(timestamptz) FROM PUBLIC")
    op.execute(f"GRANT EXECUTE ON FUNCTION purge_records(timestamptz) TO {APP_ROLE}")


def downgrade() -> None:
    op.execute("DROP FUNCTION purge_records(timestamptz)")
    op.execute("DROP SCHEMA assistant_memory CASCADE")
    op.drop_constraint(op.f("ck_orders_discount_range"), "orders", type_="check")
    op.drop_constraint(op.f("ck_orders_total_adds_up"), "orders", type_="check")
    # Orders with a discount cannot be told in the old shape. Their total stays what was
    # charged, and the rule is not applied to rows that are already there.
    op.execute(
        f"ALTER TABLE orders ADD CONSTRAINT ck_orders_total_adds_up CHECK ({TOTAL.format('')})"
        " NOT VALID"
    )
    op.drop_column("tenants", "ai_enabled")
    op.drop_column("orders", "offer_name_hi")
    op.drop_column("orders", "offer_name_en")
    op.drop_column("orders", "discount_paise")
    op.drop_constraint(op.f("fk_carts_tenant_id_offer_id"), "carts", type_="foreignkey")
    op.drop_index(op.f("ix_carts_tenant_id_offer_id"), table_name="carts")
    op.drop_column("carts", "offer_id")
    op.drop_index(
        "ix_chat_turns_open",
        table_name="chat_turns",
        postgresql_where=sa.text("state IN ('queued','running')"),
    )
    op.drop_table("chat_turns")
    op.drop_table("chat_events")
    op.drop_index(
        "uq_tickets_one_open", table_name="tickets", postgresql_where=sa.text("closed_at IS NULL")
    )
    op.drop_index(op.f("ix_tickets_tenant_id_table_session_id"), table_name="tickets")
    op.drop_index(op.f("ix_tickets_tenant_id_diner_session_id"), table_name="tickets")
    op.drop_table("tickets")
    op.drop_index(op.f("ix_conversations_tenant_id_table_session_id"), table_name="conversations")
    op.drop_table("conversations")
    op.drop_table("menu_embeddings")
    op.drop_index(op.f("ix_offers_tenant_id_category_id"), table_name="offers")
    op.drop_table("offers")
    op.drop_index(op.f("ix_policies_tenant_id_position"), table_name="policies")
    op.drop_table("policies")
    op.drop_table("ai_spend")
