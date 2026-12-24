"""Add request metrics for admin monitoring."""
import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "0003_request_metrics"
down_revision = "0002_document_processing_logs"
branch_labels = None
depends_on = None


def upgrade():
    if sa.inspect(op.get_bind()).has_table("request_metrics"):
        return
    op.create_table(
        "request_metrics",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("user_id", postgresql.UUID(as_uuid=True),
                  sa.ForeignKey("users.id", ondelete="SET NULL"), nullable=True),
        sa.Column("username", sa.String(80), nullable=False),
        sa.Column("role", sa.String(20), nullable=False),
        sa.Column("conversation_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("message_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("request_id", sa.String(64), nullable=True),
        sa.Column("route", sa.String(30), nullable=True),
        sa.Column("status", sa.String(20), nullable=False),
        sa.Column("source", sa.String(30), nullable=True),
        sa.Column("question_preview", sa.String(200), nullable=False),
        sa.Column("total_ms", sa.Float(), nullable=False),
        sa.Column("stage_ms", postgresql.JSONB(), nullable=False),
        sa.Column("llm_model", sa.String(120), nullable=True),
        sa.Column("llm_ms", sa.Float(), nullable=True),
        sa.Column("prompt_tokens", sa.Integer(), nullable=True),
        sa.Column("completion_tokens", sa.Integer(), nullable=True),
        sa.Column("cost_estimate", sa.Float(), nullable=True),
        sa.Column("cost_currency", sa.String(10), nullable=True),
        sa.Column("cache_status", sa.String(30), nullable=True),
        sa.Column("source_count", sa.Integer(), nullable=True),
        sa.Column("cited_count", sa.Integer(), nullable=True),
        sa.Column("citation_status", sa.String(40), nullable=True),
        sa.Column("answer_chars", sa.Integer(), nullable=True),
        sa.Column("error_type", sa.String(120), nullable=True),
    )
    op.create_index("ix_request_metrics_created_at", "request_metrics", ["created_at"])
    op.create_index("ix_request_metrics_user_id", "request_metrics", ["user_id"])


def downgrade():
    if sa.inspect(op.get_bind()).has_table("request_metrics"):
        op.drop_table("request_metrics")
