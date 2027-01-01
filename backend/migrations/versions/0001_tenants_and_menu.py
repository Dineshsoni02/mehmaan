"""tenants and menu"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

from app.rls import APP_ROLE, protect

revision = "0001"
down_revision = None


def upgrade() -> None:
    op.create_table(
        "tenants",
        sa.Column("slug", sa.Text(), nullable=False),
        sa.Column("name_en", sa.Text(), nullable=False),
        sa.Column("name_hi", sa.Text(), server_default="", nullable=False),
        sa.Column("timezone", sa.Text(), server_default="Asia/Kolkata", nullable=False),
        sa.Column("id", sa.Uuid(), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_tenants")),
        sa.UniqueConstraint("slug", name=op.f("uq_tenants_slug")),
    )
    op.create_table(
        "menu_categories",
        sa.Column("name_en", sa.Text(), nullable=False),
        sa.Column("name_hi", sa.Text(), nullable=False),
        sa.Column("position", sa.Integer(), server_default="0", nullable=False),
        sa.Column("tenant_id", sa.Uuid(), nullable=False),
        sa.Column("id", sa.Uuid(), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.ForeignKeyConstraint(
            ["tenant_id"],
            ["tenants.id"],
            name=op.f("fk_menu_categories_tenant_id"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_menu_categories")),
        sa.UniqueConstraint("tenant_id", "id", name=op.f("uq_menu_categories_tenant_id_id")),
    )
    op.create_index(
        op.f("ix_menu_categories_tenant_id_position"),
        "menu_categories",
        ["tenant_id", "position"],
        unique=False,
    )
    op.create_table(
        "tenant_directory",
        sa.Column("slug", sa.Text(), nullable=False),
        sa.Column("tenant_id", sa.Uuid(), nullable=False),
        sa.ForeignKeyConstraint(
            ["tenant_id"],
            ["tenants.id"],
            name=op.f("fk_tenant_directory_tenant_id"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("slug", name=op.f("pk_tenant_directory")),
        sa.UniqueConstraint("tenant_id", name=op.f("uq_tenant_directory_tenant_id")),
    )
    op.create_table(
        "menu_items",
        sa.Column("category_id", sa.Uuid(), nullable=False),
        sa.Column("position", sa.Integer(), server_default="0", nullable=False),
        sa.Column("name_en", sa.Text(), nullable=False),
        sa.Column("name_hi", sa.Text(), nullable=False),
        sa.Column("name_roman", sa.Text(), server_default="", nullable=False),
        sa.Column("description_en", sa.Text(), server_default="", nullable=False),
        sa.Column("description_hi", sa.Text(), server_default="", nullable=False),
        sa.Column("price_paise", sa.Integer(), nullable=False),
        sa.Column("tax_rate_bp", sa.Integer(), server_default="500", nullable=False),
        sa.Column("diet", sa.Text(), nullable=False),
        sa.Column("spice", sa.Integer(), server_default="0", nullable=False),
        sa.Column("allergens", sa.ARRAY(sa.Text()), nullable=True),
        sa.Column("art", sa.Text(), server_default="", nullable=False),
        sa.Column("in_stock", sa.Boolean(), server_default=sa.text("true"), nullable=False),
        sa.Column("stock_count", sa.Integer(), nullable=True),
        sa.Column("archived", sa.Boolean(), server_default=sa.text("false"), nullable=False),
        sa.Column("tenant_id", sa.Uuid(), nullable=False),
        sa.Column("id", sa.Uuid(), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint(
            "diet IN ('veg','vegan','egg','non_veg')", name=op.f("ck_menu_items_diet_known")
        ),
        sa.CheckConstraint("price_paise >= 0", name=op.f("ck_menu_items_price_not_negative")),
        sa.CheckConstraint("spice BETWEEN 0 AND 3", name=op.f("ck_menu_items_spice_range")),
        sa.CheckConstraint(
            "stock_count IS NULL OR stock_count >= 0", name=op.f("ck_menu_items_stock_not_negative")
        ),
        sa.CheckConstraint(
            "tax_rate_bp BETWEEN 0 AND 10000", name=op.f("ck_menu_items_tax_rate_range")
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id", "category_id"],
            ["menu_categories.tenant_id", "menu_categories.id"],
            name=op.f("fk_menu_items_tenant_id_category_id"),
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id"], ["tenants.id"], name=op.f("fk_menu_items_tenant_id"), ondelete="CASCADE"
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_menu_items")),
        sa.UniqueConstraint("tenant_id", "id", name=op.f("uq_menu_items_tenant_id_id")),
    )
    op.create_index(
        op.f("ix_menu_items_tenant_id_category_id_position"),
        "menu_items",
        ["tenant_id", "category_id", "position"],
        unique=False,
    )
    op.create_table(
        "menu_option_groups",
        sa.Column("menu_item_id", sa.Uuid(), nullable=False),
        sa.Column("position", sa.Integer(), server_default="0", nullable=False),
        sa.Column("name_en", sa.Text(), nullable=False),
        sa.Column("name_hi", sa.Text(), nullable=False),
        sa.Column("min_select", sa.Integer(), server_default="0", nullable=False),
        sa.Column("max_select", sa.Integer(), server_default="1", nullable=False),
        sa.Column("tenant_id", sa.Uuid(), nullable=False),
        sa.Column("id", sa.Uuid(), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.CheckConstraint(
            "min_select >= 0 AND max_select >= min_select",
            name=op.f("ck_menu_option_groups_select_range"),
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id", "menu_item_id"],
            ["menu_items.tenant_id", "menu_items.id"],
            name=op.f("fk_menu_option_groups_tenant_id_menu_item_id"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id"],
            ["tenants.id"],
            name=op.f("fk_menu_option_groups_tenant_id"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_menu_option_groups")),
        sa.UniqueConstraint("tenant_id", "id", name=op.f("uq_menu_option_groups_tenant_id_id")),
    )
    op.create_index(
        op.f("ix_menu_option_groups_tenant_id_menu_item_id"),
        "menu_option_groups",
        ["tenant_id", "menu_item_id"],
        unique=False,
    )
    op.create_table(
        "menu_options",
        sa.Column("group_id", sa.Uuid(), nullable=False),
        sa.Column("position", sa.Integer(), server_default="0", nullable=False),
        sa.Column("name_en", sa.Text(), nullable=False),
        sa.Column("name_hi", sa.Text(), nullable=False),
        sa.Column("price_delta_paise", sa.Integer(), server_default="0", nullable=False),
        sa.Column("in_stock", sa.Boolean(), server_default=sa.text("true"), nullable=False),
        sa.Column("tenant_id", sa.Uuid(), nullable=False),
        sa.Column("id", sa.Uuid(), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.ForeignKeyConstraint(
            ["tenant_id", "group_id"],
            ["menu_option_groups.tenant_id", "menu_option_groups.id"],
            name=op.f("fk_menu_options_tenant_id_group_id"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id"],
            ["tenants.id"],
            name=op.f("fk_menu_options_tenant_id"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_menu_options")),
        sa.UniqueConstraint("tenant_id", "id", name=op.f("uq_menu_options_tenant_id_id")),
    )
    op.create_index(
        op.f("ix_menu_options_tenant_id_group_id"),
        "menu_options",
        ["tenant_id", "group_id"],
        unique=False,
    )
    for table in ("menu_categories", "menu_items", "menu_option_groups", "menu_options"):
        for statement in protect(table, grants="SELECT"):
            op.execute(statement)
    for statement in protect("tenants", grants="SELECT", tenant_column="id"):
        op.execute(statement)
    # Holds only slug -> id, needed before a tenant is known. No row-level security.
    op.execute(f"GRANT SELECT ON tenant_directory TO {APP_ROLE}")


def downgrade() -> None:
    op.drop_index(op.f("ix_menu_options_tenant_id_group_id"), table_name="menu_options")
    op.drop_table("menu_options")
    op.drop_index(
        op.f("ix_menu_option_groups_tenant_id_menu_item_id"), table_name="menu_option_groups"
    )
    op.drop_table("menu_option_groups")
    op.drop_index(op.f("ix_menu_items_tenant_id_category_id_position"), table_name="menu_items")
    op.drop_table("menu_items")
    op.drop_table("tenant_directory")
    op.drop_index(op.f("ix_menu_categories_tenant_id_position"), table_name="menu_categories")
    op.drop_table("menu_categories")
    op.drop_table("tenants")
