"""Add date_made_public to aiod_entry

The datetime on which an asset became PUBLISHED. Assets that are already PUBLISHED get the
decision date of the review that accepted them, or their date_created if they were never reviewed.

Revision ID: 7c3e1b9a5d42
Revises: 2d176415a43c
Create Date: 2026-10-30 12:00:00.000000

"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

# revision identifiers, used by Alembic.
revision: str = "7c3e1b9a5d42"
down_revision: Union[str, None] = "2d176415a43c"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column("aiod_entry", sa.Column("date_made_public", sa.DateTime(), nullable=True))
    op.execute("""
        UPDATE aiod_entry
        JOIN (
            SELECT asset_review.aiod_entry_identifier, MIN(review.decision_date) AS decision_date
            FROM asset_review
            JOIN review ON review.submission_identifier = asset_review.review_identifier
            WHERE review.decision = 'ACCEPTED'
            GROUP BY asset_review.aiod_entry_identifier
        ) AS accepted ON accepted.aiod_entry_identifier = aiod_entry.identifier
        SET aiod_entry.date_made_public = accepted.decision_date
        WHERE aiod_entry.status = 'PUBLISHED'
    """)
    op.execute("""
        UPDATE aiod_entry
        SET date_made_public = date_created
        WHERE status = 'PUBLISHED' AND date_made_public IS NULL
    """)


def downgrade() -> None:
    op.drop_column("aiod_entry", "date_made_public")
