"""Add per-document processing logs."""
import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "0002_document_processing_logs"
down_revision = "0001_initial"
branch_labels = None
depends_on = None


def upgrade():
    columns = {column["name"] for column in sa.inspect(op.get_bind()).get_columns("documents")}
    if "processing_logs" not in columns:
        op.add_column(
            "documents",
            sa.Column(
                "processing_logs",
                postgresql.JSONB(),
                server_default=sa.text("'[]'::jsonb"),
                nullable=False,
            ),
        )
        op.alter_column("documents", "processing_logs", server_default=None)


def downgrade():
    columns = {column["name"] for column in sa.inspect(op.get_bind()).get_columns("documents")}
    if "processing_logs" in columns:
        op.drop_column("documents", "processing_logs")
