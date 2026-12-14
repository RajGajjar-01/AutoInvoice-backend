"""add document counters and the register of issued document numbers

Revision ID: f6a7b8c9d0e1
Revises: e5f6a7b8c9d0
Create Date: 2026-12-14 00:00:00.000000

"""
from alembic import op
import sqlalchemy as sa

revision = "f6a7b8c9d0e1"
down_revision = "e5f6a7b8c9d0"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "document_counters",
        sa.Column("owner_id", sa.UUID(), nullable=False),
        sa.Column("document_type", sa.String(20), nullable=False),
        sa.Column("financial_year", sa.Integer(), nullable=False),
        sa.Column("last_value", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["owner_id"], ["user.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("owner_id", "document_type", "financial_year"),
    )
    op.create_table(
        "issued_document_numbers",
        sa.Column("owner_id", sa.UUID(), nullable=False),
        sa.Column("document_type", sa.String(20), nullable=False),
        sa.Column("financial_year", sa.Integer(), nullable=False),
        sa.Column("number_key", sa.String(50), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["owner_id"], ["user.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint(
            "owner_id", "document_type", "financial_year", "number_key"
        ),
    )
    # Existing documents keep their numbers, and those numbers count as used.
    # Duplicates already in the data are tolerated (the first one wins).
    op.execute(
        """
        INSERT INTO issued_document_numbers
            (owner_id, document_type, financial_year, number_key, created_at)
        SELECT owner_id, document_type,
               CASE WHEN EXTRACT(MONTH FROM invoice_date) >= 4
                    THEN EXTRACT(YEAR FROM invoice_date)::int
                    ELSE EXTRACT(YEAR FROM invoice_date)::int - 1 END,
               UPPER(TRIM(invoice_number)),
               COALESCE(created_at, now())
        FROM invoices
        ON CONFLICT DO NOTHING
        """
    )


def downgrade():
    op.drop_table("issued_document_numbers")
    op.drop_table("document_counters")
