"""Multiple local image configurations and operation defaults.

Revision ID: 0006_ai_configs
Revises: 0005_two_view_workspace
"""
from alembic import op

revision="0006_ai_configs"
down_revision="0005_two_view_workspace"
branch_labels=None
depends_on=None


def upgrade():
    op.execute("""CREATE TABLE ai_config (
        config_id TEXT PRIMARY KEY, provider_id TEXT NOT NULL, display_name TEXT NOT NULL,
        model_id TEXT NOT NULL, credential_ref TEXT NOT NULL, enabled INTEGER NOT NULL DEFAULT 1,
        roles_json TEXT NOT NULL, endpoint_profile TEXT, base_url TEXT,
        revision INTEGER NOT NULL DEFAULT 1, created_at TEXT NOT NULL, updated_at TEXT NOT NULL,
        deleted_at TEXT
    )""")
    op.execute("""CREATE TABLE ai_role_default (
        role TEXT PRIMARY KEY, config_id TEXT NOT NULL REFERENCES ai_config(config_id)
    )""")
    op.execute("""INSERT INTO ai_config(config_id,provider_id,display_name,model_id,
        credential_ref,enabled,roles_json,endpoint_profile,base_url,revision,created_at,updated_at)
        SELECT provider_id,provider_id,provider_id || ' · ' || model_id,model_id,
        credential_ref,enabled,'["prepare","generate","refine"]',endpoint_profile,
        base_url,revision,updated_at,updated_at FROM provider_config""")
    for role in ("prepare","generate","refine"):
        op.execute(f"""INSERT INTO ai_role_default(role,config_id)
            SELECT '{role}',config_id FROM ai_config WHERE enabled=1
            ORDER BY updated_at DESC,config_id LIMIT 1""")


def downgrade():
    op.execute("DROP TABLE ai_role_default")
    op.execute("DROP TABLE ai_config")
