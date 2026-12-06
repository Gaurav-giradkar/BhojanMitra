"""Identity tables: users, platform_admins, organizations, organization_memberships, volunteer_profiles,
audit_logs (DATABASE_SCHEMA.md §5, §6.1, §13.4). audit_logs is append-only via trigger.

Revision ID: 0002
Revises: 0001
Create Date: 2026-12-06
"""

from collections.abc import Sequence

import geoalchemy2
import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0002"
down_revision: str | None = "0001"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

UUID_PK = dict(server_default=sa.text("gen_random_uuid()"), nullable=False)


def _ts() -> list[sa.Column]:
    return [
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
    ]


def upgrade() -> None:
    op.create_table(
        "users",
        sa.Column("id", sa.Uuid(), **UUID_PK),
        sa.Column("firebase_uid", sa.String(128), nullable=False),
        sa.Column("email", sa.String(320)),
        sa.Column("display_name", sa.String(160), nullable=False),
        sa.Column("phone", sa.String(32)),
        sa.Column("status", sa.String(20), server_default="ACTIVE", nullable=False),
        sa.Column("last_login_at", sa.DateTime(timezone=True)),
        *_ts(),
        sa.CheckConstraint("status IN ('ACTIVE', 'SUSPENDED', 'DEACTIVATED')", name="ck_users_status"),
        sa.PrimaryKeyConstraint("id", name="pk_users"),
        sa.UniqueConstraint("firebase_uid", name="uq_users_firebase_uid"),
    )
    op.create_index("ix_users_email", "users", ["email"])

    op.create_table(
        "platform_admins",
        sa.Column("user_id", sa.Uuid(), nullable=False),
        sa.Column("admin_role", sa.String(30), server_default="ADMIN", nullable=False),
        sa.Column("granted_by", sa.Uuid()),
        sa.Column("granted_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("status", sa.String(20), server_default="ACTIVE", nullable=False),
        sa.CheckConstraint("status IN ('ACTIVE', 'REVOKED')", name="ck_platform_admins_status"),
        sa.CheckConstraint("admin_role = 'ADMIN'", name="ck_platform_admins_admin_role"),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], name="fk_platform_admins_user_id_users"),
        sa.ForeignKeyConstraint(["granted_by"], ["users.id"], name="fk_platform_admins_granted_by_users"),
        sa.PrimaryKeyConstraint("user_id", name="pk_platform_admins"),
    )

    op.create_table(
        "organizations",
        sa.Column("id", sa.Uuid(), **UUID_PK),
        sa.Column("organization_type", sa.String(20), nullable=False),
        sa.Column("legal_name", sa.String(200), nullable=False),
        sa.Column("display_name", sa.String(160), nullable=False),
        sa.Column("registration_reference", sa.String(100)),
        sa.Column("email", sa.String(320)),
        sa.Column("phone", sa.String(32)),
        sa.Column("address_line1", sa.String(200), nullable=False),
        sa.Column("address_line2", sa.String(200)),
        sa.Column("locality", sa.String(120)),
        sa.Column("city", sa.String(120), nullable=False),
        sa.Column("region", sa.String(120), nullable=False),
        sa.Column("postal_code", sa.String(20)),
        sa.Column("country_code", sa.String(2), nullable=False),
        sa.Column(
            "location",
            geoalchemy2.Geography(geometry_type="POINT", srid=4326, spatial_index=False),
            nullable=True,
        ),
        sa.Column("verification_status", sa.String(24), server_default="PENDING_VERIFICATION", nullable=False),
        sa.Column("operational_status", sa.String(20), server_default="INACTIVE", nullable=False),
        *_ts(),
        sa.CheckConstraint("organization_type IN ('DONOR', 'RECIPIENT')", name="ck_organizations_organization_type"),
        sa.CheckConstraint(
            "verification_status IN ('PENDING_VERIFICATION', 'VERIFIED', 'REJECTED', 'SUSPENDED')",
            name="ck_organizations_verification_status",
        ),
        sa.CheckConstraint(
            "operational_status IN ('ACTIVE', 'INACTIVE', 'SUSPENDED')", name="ck_organizations_operational_status"
        ),
        sa.PrimaryKeyConstraint("id", name="pk_organizations"),
    )
    op.create_index("ix_organizations_status", "organizations", ["verification_status", "operational_status"])
    op.create_index("idx_organizations_location", "organizations", ["location"], postgresql_using="gist")

    op.create_table(
        "organization_memberships",
        sa.Column("id", sa.Uuid(), **UUID_PK),
        sa.Column("organization_id", sa.Uuid(), nullable=False),
        sa.Column("user_id", sa.Uuid(), nullable=False),
        sa.Column("membership_role", sa.String(20), nullable=False),
        sa.Column("status", sa.String(20), nullable=False),
        sa.Column("invited_by", sa.Uuid()),
        *_ts(),
        sa.CheckConstraint(
            "membership_role IN ('OWNER', 'MANAGER', 'STAFF')", name="ck_organization_memberships_membership_role"
        ),
        sa.CheckConstraint("status IN ('INVITED', 'ACTIVE', 'REVOKED')", name="ck_organization_memberships_status"),
        sa.ForeignKeyConstraint(
            ["organization_id"], ["organizations.id"], name="fk_organization_memberships_organization_id_organizations"
        ),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], name="fk_organization_memberships_user_id_users"),
        sa.ForeignKeyConstraint(["invited_by"], ["users.id"], name="fk_organization_memberships_invited_by_users"),
        sa.PrimaryKeyConstraint("id", name="pk_organization_memberships"),
        sa.UniqueConstraint("organization_id", "user_id", name="uq_organization_memberships_org_user"),
    )
    op.create_index("ix_organization_memberships_user", "organization_memberships", ["user_id"])
    op.create_index(
        "uq_organization_memberships_one_active_owner",
        "organization_memberships",
        ["organization_id"],
        unique=True,
        postgresql_where=sa.text("membership_role = 'OWNER' AND status = 'ACTIVE'"),
    )

    op.create_table(
        "volunteer_profiles",
        sa.Column("id", sa.Uuid(), **UUID_PK),
        sa.Column("user_id", sa.Uuid(), nullable=False),
        sa.Column("verification_status", sa.String(20), server_default="PENDING", nullable=False),
        sa.Column("availability_status", sa.String(20), server_default="UNAVAILABLE", nullable=False),
        sa.Column(
            "home_location",
            geoalchemy2.Geography(geometry_type="POINT", srid=4326, spatial_index=False),
            nullable=True,
        ),
        sa.Column("emergency_contact", sa.String(32)),
        *_ts(),
        sa.CheckConstraint(
            "verification_status IN ('PENDING', 'ACTIVE', 'REJECTED', 'SUSPENDED')",
            name="ck_volunteer_profiles_verification_status",
        ),
        sa.CheckConstraint(
            "availability_status IN ('AVAILABLE', 'UNAVAILABLE', 'ON_TASK')",
            name="ck_volunteer_profiles_availability_status",
        ),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], name="fk_volunteer_profiles_user_id_users"),
        sa.PrimaryKeyConstraint("id", name="pk_volunteer_profiles"),
        sa.UniqueConstraint("user_id", name="uq_volunteer_profiles_user_id"),
    )
    op.create_index(
        "idx_volunteer_profiles_home_location", "volunteer_profiles", ["home_location"], postgresql_using="gist"
    )

    op.create_table(
        "audit_logs",
        sa.Column("id", sa.Uuid(), **UUID_PK),
        sa.Column("actor_user_id", sa.Uuid()),
        sa.Column("actor_type", sa.String(16), nullable=False),
        sa.Column("action", sa.String(80), nullable=False),
        sa.Column("entity_type", sa.String(40), nullable=False),
        sa.Column("entity_id", sa.Uuid(), nullable=False),
        sa.Column("before_data", postgresql.JSONB()),
        sa.Column("after_data", postgresql.JSONB()),
        sa.Column("reason", sa.Text()),
        sa.Column("correlation_id", sa.Uuid()),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.CheckConstraint("actor_type IN ('USER', 'ADMIN', 'SYSTEM')", name="ck_audit_logs_actor_type"),
        sa.ForeignKeyConstraint(["actor_user_id"], ["users.id"], name="fk_audit_logs_actor_user_id_users"),
        sa.PrimaryKeyConstraint("id", name="pk_audit_logs"),
    )
    op.create_index("ix_audit_logs_entity", "audit_logs", ["entity_type", "entity_id", "created_at"])
    op.execute(
        """
        CREATE FUNCTION audit_logs_block_mutation() RETURNS trigger LANGUAGE plpgsql AS $$
        BEGIN
          RAISE EXCEPTION 'audit_logs is append-only';
        END $$;
        """
    )
    op.execute(
        "CREATE TRIGGER audit_logs_append_only BEFORE UPDATE OR DELETE ON audit_logs "
        "FOR EACH ROW EXECUTE FUNCTION audit_logs_block_mutation()"
    )


def downgrade() -> None:
    op.execute("DROP TRIGGER IF EXISTS audit_logs_append_only ON audit_logs")
    op.execute("DROP FUNCTION IF EXISTS audit_logs_block_mutation()")
    for table in (
        "audit_logs",
        "volunteer_profiles",
        "organization_memberships",
        "organizations",
        "platform_admins",
        "users",
    ):
        op.drop_table(table)
