"""customers"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

from app.rls import APP_ROLE, protect

revision = "0006"
down_revision = "0005"


def upgrade() -> None:
    op.create_table(
        "customers",
        sa.Column("token_hash", sa.LargeBinary(), nullable=False),
        sa.Column("name_sealed", sa.LargeBinary(), nullable=True),
        sa.Column("phone_sealed", sa.LargeBinary(), nullable=True),
        sa.Column("phone_hash", sa.LargeBinary(), nullable=True),
        sa.Column("messages", sa.Boolean(), server_default=sa.text("false"), nullable=False),
        sa.Column("diet", sa.Text(), nullable=True),
        sa.Column("lang", sa.Text(), server_default="en", nullable=False),
        sa.Column("notes_sealed", sa.LargeBinary(), nullable=True),
        sa.Column(
            "last_seen_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column("visits", sa.Integer(), server_default="0", nullable=False),
        sa.Column("spent_paise", sa.BigInteger(), server_default="0", nullable=False),
        sa.Column("last_visit_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("segments", sa.ARRAY(sa.Text()), server_default=sa.text("'{}'"), nullable=False),
        sa.Column("tenant_id", sa.Uuid(), nullable=False),
        sa.Column("id", sa.Uuid(), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint("diet IS NULL OR diet = 'veg'", name=op.f("ck_customers_diet_known")),
        sa.CheckConstraint(
            "messages OR phone_sealed IS NULL", name=op.f("ck_customers_number_needs_consent")
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id"], ["tenants.id"], name=op.f("fk_customers_tenant_id"), ondelete="CASCADE"
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_customers")),
        sa.UniqueConstraint("tenant_id", "id", name=op.f("uq_customers_tenant_id_id")),
        sa.UniqueConstraint("token_hash", name=op.f("uq_customers_token_hash")),
    )
    op.create_index(
        op.f("ix_customers_tenant_id_last_visit_at"),
        "customers",
        ["tenant_id", "last_visit_at"],
        unique=False,
    )
    op.create_index(
        op.f("ix_customers_tenant_id_phone_hash"),
        "customers",
        ["tenant_id", "phone_hash"],
        unique=False,
    )
    op.create_table(
        "consents",
        sa.Column("customer_id", sa.Uuid(), nullable=False),
        sa.Column(
            "at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False
        ),
        sa.Column("purpose", sa.Text(), nullable=False),
        sa.Column("granted", sa.Boolean(), nullable=False),
        sa.Column("wording", sa.Integer(), nullable=False),
        sa.Column("lang", sa.Text(), nullable=False),
        sa.Column("tenant_id", sa.Uuid(), nullable=False),
        sa.Column("id", sa.Uuid(), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.CheckConstraint(
            "purpose IN ('remember','messages')", name=op.f("ck_consents_purpose_known")
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id", "customer_id"],
            ["customers.tenant_id", "customers.id"],
            name=op.f("fk_consents_tenant_id_customer_id"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id"], ["tenants.id"], name=op.f("fk_consents_tenant_id"), ondelete="CASCADE"
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_consents")),
    )
    op.create_index(
        op.f("ix_consents_tenant_id_customer_id"),
        "consents",
        ["tenant_id", "customer_id"],
        unique=False,
    )
    op.create_table(
        "message_drafts",
        sa.Column("segment", sa.Text(), nullable=False),
        sa.Column("offer_id", sa.Uuid(), nullable=True),
        sa.Column("body_en", sa.Text(), nullable=False),
        sa.Column("body_hi", sa.Text(), nullable=False),
        sa.Column("source", sa.Text(), nullable=False),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column("tenant_id", sa.Uuid(), nullable=False),
        sa.Column("id", sa.Uuid(), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint(
            "segment IN ('new','regular','lapsed','high_value')",
            name=op.f("ck_message_drafts_segment_known"),
        ),
        sa.CheckConstraint(
            "source IN ('template','assistant')", name=op.f("ck_message_drafts_source_known")
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id", "offer_id"],
            ["offers.tenant_id", "offers.id"],
            name=op.f("fk_message_drafts_tenant_id_offer_id"),
            ondelete="SET NULL (offer_id)",
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id"],
            ["tenants.id"],
            name=op.f("fk_message_drafts_tenant_id"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_message_drafts")),
    )
    op.create_index(
        op.f("ix_message_drafts_tenant_id_created_at"),
        "message_drafts",
        ["tenant_id", "created_at"],
        unique=False,
    )
    op.create_index(
        op.f("ix_message_drafts_tenant_id_offer_id"),
        "message_drafts",
        ["tenant_id", "offer_id"],
        unique=False,
    )
    op.add_column("diner_sessions", sa.Column("customer_id", sa.Uuid(), nullable=True))
    op.create_index(
        op.f("ix_diner_sessions_tenant_id_customer_id"),
        "diner_sessions",
        ["tenant_id", "customer_id"],
        unique=False,
    )
    op.create_foreign_key(
        op.f("fk_diner_sessions_tenant_id_customer_id"),
        "diner_sessions",
        "customers",
        ["tenant_id", "customer_id"],
        ["tenant_id", "id"],
        ondelete="SET NULL (customer_id)",
    )
    op.add_column(
        "tenants",
        sa.Column("high_value_paise", sa.Integer(), server_default="500000", nullable=False),
    )
    # Consents are only added. They go together with the guest, by the foreign key.
    for table, grants in (
        ("customers", "SELECT, INSERT, UPDATE, DELETE"),
        ("consents", "SELECT, INSERT"),
        ("message_drafts", "SELECT, INSERT, UPDATE, DELETE"),
    ):
        for statement in protect(table, grants=grants):
            op.execute(statement)
    op.execute(f"GRANT UPDATE (customer_id) ON diner_sessions TO {APP_ROLE}")
    op.execute(f"GRANT UPDATE (high_value_paise) ON tenants TO {APP_ROLE}")


def downgrade() -> None:
    op.drop_column("tenants", "high_value_paise")
    op.drop_constraint(
        op.f("fk_diner_sessions_tenant_id_customer_id"), "diner_sessions", type_="foreignkey"
    )
    op.drop_index(op.f("ix_diner_sessions_tenant_id_customer_id"), table_name="diner_sessions")
    op.drop_column("diner_sessions", "customer_id")
    op.drop_index(op.f("ix_message_drafts_tenant_id_offer_id"), table_name="message_drafts")
    op.drop_index(op.f("ix_message_drafts_tenant_id_created_at"), table_name="message_drafts")
    op.drop_table("message_drafts")
    op.drop_index(op.f("ix_consents_tenant_id_customer_id"), table_name="consents")
    op.drop_table("consents")
    op.drop_index(op.f("ix_customers_tenant_id_phone_hash"), table_name="customers")
    op.drop_index(op.f("ix_customers_tenant_id_last_visit_at"), table_name="customers")
    op.drop_table("customers")
