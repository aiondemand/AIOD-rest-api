"""Add FundingOpportunity

Revision ID: a9f3c2e81b47
Revises: 7c3e1b9a5d42
Create Date: 2026-12-29 01:00:00.000000

"""

from typing import Sequence, Union

from alembic import op
from sqlmodel import SQLModel

from database.model.news.funding_opportunity import FundingOpportunity  # noqa: F401

# revision identifiers, used by Alembic.
revision: str = "a9f3c2e81b47"
down_revision: Union[str, None] = "7c3e1b9a5d42"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

FUNDING_TABLES = [
    "funding_opportunity_type",
    "funding_opportunity",
    "contact_funding_opportunity_contact_link",
    "creator_funding_opportunity_contact_link",
    "funder_funding_opportunity_agent_link",
    "funding_opportunity_ai_paradigm_link",
    "funding_opportunity_alternate_name_link",
    "funding_opportunity_application_area_link",
    "funding_opportunity_funding_opportunity_type_link",
    "funding_opportunity_industrial_sector_link",
    "funding_opportunity_keyword_link",
    "funding_opportunity_news_category_link",
    "funding_opportunity_relevant_link_link",
    "funding_opportunity_research_area_link",
    "funding_opportunity_scientific_domain_link",
    "media_funding_opportunity",
    "note_funding_opportunity",
]


def upgrade() -> None:
    bind = op.get_bind()
    tables = [SQLModel.metadata.tables[name] for name in FUNDING_TABLES]
    SQLModel.metadata.create_all(bind, tables=tables)


def downgrade() -> None:
    bind = op.get_bind()
    tables = [SQLModel.metadata.tables[name] for name in reversed(FUNDING_TABLES)]
    SQLModel.metadata.drop_all(bind, tables=tables)
