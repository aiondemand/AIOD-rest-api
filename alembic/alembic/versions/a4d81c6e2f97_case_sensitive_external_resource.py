"""Make external resources case sensitive

URLs may be case sensitive (e.g. YouTube videos) and longer than 256 characters, so the
external resources of resource bundles no longer have the lowercase constraint and the unique
index of named relations, like relevant_link (19f12fe539c7). The table is empty on production.

Revision ID: a4d81c6e2f97
Revises: 7c3e1b9a5d42
Create Date: 2026-12-09 12:00:00.000000

"""

from typing import Sequence, Union

from alembic import op
from sqlalchemy import String

# revision identifiers, used by Alembic.
revision: str = "a4d81c6e2f97"
down_revision: Union[str, None] = "7c3e1b9a5d42"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.execute("ALTER TABLE external_resource DROP CONSTRAINT ExternalResource_name_lowercase")
    # MySQL compares names case-insensitively, so the unique index would reject two URLs that
    # differ only in case.
    op.drop_index(index_name="ix_external_resource_name", table_name="external_resource")
    op.alter_column(
        table_name="external_resource",
        column_name="name",
        type_=String(length=2000),
        existing_type=String(length=256),
        existing_nullable=False,
    )


def downgrade() -> None:
    # The lowercase constraint cannot be restored once URLs with capitals are stored.
    pass
