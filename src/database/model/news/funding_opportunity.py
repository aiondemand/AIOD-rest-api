from datetime import datetime
from decimal import Decimal
from typing import Optional

from sqlmodel import Field, Relationship

from database.model.agent.agent_table import AgentTable
from database.model.ai_resource.resource import AIResource
from database.model.ai_resource.text import TextORM, Text
from database.model.field_length import LONG
from database.model.helper_functions import many_to_many_link_factory
from database.model.news.funding_opportunity_type import FundingOpportunityType
from database.model.news.news import NewsBase
from database.model.news.news_category import NewsCategory
from database.model.relationships import ManyToMany, OneToOne
from database.model.serializers import (
    AttributeSerializer,
    CastDeserializer,
    FindByIdentifierDeserializerList,
    FindByNameDeserializerList,
)
from versioning import Version, VersionedResource, VersionedResourceCollection


class FundingOpportunityBase(NewsBase):
    opening_date: datetime | None = Field(
        description="The start date of the application for the funding opportunity.",
        default=None,
        schema_extra={"example": "2026-01-15T00:00:00"},
    )
    closing_date: datetime | None = Field(
        description="The end date of the application for the funding opportunity.",
        default=None,
        schema_extra={"example": "2026-03-31T23:59:59"},
    )
    minimum_contribution: Decimal | None = Field(
        description="The lowest amount of funding that can be requested or granted.",
        default=None,
        schema_extra={"example": 10000},
    )
    maximum_contribution: Decimal | None = Field(
        description="The highest amount of funding that can be requested or granted.",
        default=None,
        schema_extra={"example": 150000},
    )
    announcement_page: str | None = Field(
        description="The web page where the original announcement is published.",
        max_length=LONG,
        default=None,
        schema_extra={"example": "https://example.com/funding/announcement"},
    )
    submission_platform: str | None = Field(
        description="The web address of the platform where applications are submitted.",
        max_length=LONG,
        default=None,
        schema_extra={"example": "https://example.com/funding/submit"},
    )


class FundingOpportunity(FundingOpportunityBase, AIResource, table=True):  # type: ignore [call-arg]
    __tablename__ = "funding_opportunity"
    __abbreviation__ = "fund"
    __plural__ = "funding opportunities"

    category: list[NewsCategory] = Relationship(  # type: ignore[valid-type]
        link_model=many_to_many_link_factory(
            "funding_opportunity", NewsCategory.__tablename__, from_identifier_type=str
        )
    )
    type: list[FundingOpportunityType] = Relationship(  # type: ignore[valid-type]
        link_model=many_to_many_link_factory(
            "funding_opportunity",
            FundingOpportunityType.__tablename__,
            from_identifier_type=str,
        )
    )
    funder: list["AgentTable"] = Relationship(
        link_model=many_to_many_link_factory(
            "funding_opportunity",
            AgentTable.__tablename__,
            table_prefix="funder",
            from_identifier_type=str,
            to_identifier_type=str,
        ),
    )
    content_identifier: int | None = Field(
        index=True,
        description="Alternative for using .distributions[*].content_url, to make it easier to add "
        "textual content. ",
        foreign_key="text.identifier",
    )
    content: TextORM | None = Relationship(
        sa_relationship_kwargs={"foreign_keys": "[FundingOpportunity.content_identifier]"}
    )

    class RelationshipConfig(AIResource.RelationshipConfig):
        category: list[str] = ManyToMany(
            description="News categories related to this funding opportunity.",
            _serializer=AttributeSerializer("name"),
            deserializer=FindByNameDeserializerList(NewsCategory),
            example=["Education"],
            default_factory_pydantic=list,
        )
        type: list[str] = ManyToMany(
            description="The type of funding opportunity.",
            _serializer=AttributeSerializer("name"),
            deserializer=FindByNameDeserializerList(FundingOpportunityType),
            example=["grant"],
            default_factory_pydantic=list,
        )
        funder: list[str] = ManyToMany(
            description="Links to identifiers of the agents that fund this opportunity.",
            _serializer=AttributeSerializer("identifier"),
            deserializer=FindByIdentifierDeserializerList(AgentTable),
            default_factory_pydantic=list,
            example=[],
        )
        content: Optional[Text] = OneToOne(
            deserializer=CastDeserializer(TextORM),
            on_delete_trigger_deletion_by="content_identifier",
        )


funding_opportunity_versions = VersionedResourceCollection(
    {
        Version.V2: VersionedResource(FundingOpportunity),
        Version.LATEST: VersionedResource(FundingOpportunity),
    }
)
