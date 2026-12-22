from datetime import datetime
from typing import Optional

from sqlmodel import Field, Relationship

from database.model.agent.agent_table import AgentTable
from database.model.agent.location import LocationORM, Location
from database.model.ai_resource.resource import AIResourceBase, AIResource
from database.model.ai_resource.text import TextORM, Text
from database.identifiers import IDENTIFIER_TYPE
from database.model.field_length import LONG, IDENTIFIER_LENGTH
from database.model.helper_functions import many_to_many_link_factory
from database.model.relationships import ManyToMany, ManyToOne, OneToMany, OneToOne
from database.model.serializers import (
    AttributeSerializer,
    FindByNameDeserializer,
    CastDeserializer,
    CastDeserializerList,
    FindByIdentifierDeserializerList,
)
from database.model.named_relation import create_taxonomy
from versioning import VersionedResource, Version, VersionedResourceCollection


EventMode = create_taxonomy(
    class_name="EventMode",
    table_name="event_mode",
    plural_name="event modes",
)

EventStatus = create_taxonomy(
    class_name="EventStatus",
    table_name="event_status",
    plural_name="event statuses",
)


class EventBase(AIResourceBase):
    start_date: datetime = Field(
        description="The start date and time of the event, formatted using the ISO 8601 date-time "
        "format.",
        default=None,
        schema_extra={"example": "2021-02-03T15:15:00"},
    )
    end_date: datetime | None = Field(
        description="The end date and time of the event, formatted using the ISO 8601 date-time "
        "format.",
        default=None,
        schema_extra={"example": "2022-01-01T15:15:00"},
    )
    schedule: str | None = Field(
        description="The agenda of the event.",
        max_length=LONG,
        default=None,
        schema_extra={"example": "10:00-10:30: Opening. 10:30-11:00 ..."},
    )
    registration_link: str | None = Field(
        description="The url of the registration form. It must be an http or https url with a "
        "public host name and without a username or password.",
        max_length=LONG,
        default=None,
        schema_extra={"example": "https://example.com/registration-form"},
    )
    # Did not add duration here: it can be described using start_date and end_date


class Event(EventBase, AIResource, table=True):  # type: ignore [call-arg]
    __tablename__ = "event"
    __abbreviation__ = "evnt"
    __plural__ = "events"

    content_identifier: int | None = Field(
        index=True,
        foreign_key="text.identifier",
        description="Alternative for using .distributions[*].content_url, to make it easier to add "
        "textual content. ",
    )
    content: TextORM | None = Relationship(
        sa_relationship_kwargs={"foreign_keys": "[Event.content_identifier]"}
    )
    location: list[LocationORM] = Relationship(sa_relationship_kwargs={"cascade": "all, delete"})
    performer: list["AgentTable"] = Relationship(
        link_model=many_to_many_link_factory(
            "event",
            AgentTable.__tablename__,
            table_prefix="performer",
            from_identifier_type=str,
            to_identifier_type=str,
        ),
    )
    organiser_identifier: str | None = Field(
        max_length=IDENTIFIER_LENGTH,
        sa_type=IDENTIFIER_TYPE,
        foreign_key=AgentTable.__tablename__ + ".identifier",
    )
    organiser: Optional[AgentTable] = Relationship()
    status_identifier: int | None = Field(foreign_key=EventStatus.__tablename__ + ".identifier")
    status: Optional[EventStatus] = Relationship()  # type: ignore[valid-type]
    mode_identifier: int | None = Field(foreign_key=EventMode.__tablename__ + ".identifier")
    mode: Optional[EventMode] = Relationship()  # type: ignore[valid-type]

    class RelationshipConfig(AIResource.RelationshipConfig):
        content: Optional[Text] = OneToOne(
            description="A longer text about the event, in addition to its `description`.",
            deserializer=CastDeserializer(TextORM),
            on_delete_trigger_deletion_by="content_identifier",
        )
        location: list[Location] = OneToMany(
            description="Where the event takes place, for in-person and hybrid events.",
            deserializer=CastDeserializerList(LocationORM),
            default_factory_pydantic=list,
        )
        performer: list[str] = ManyToMany(
            description="Links to identifiers of the agents (person or organization) that is "
            "contributing to this event ",
            _serializer=AttributeSerializer("identifier"),
            deserializer=FindByIdentifierDeserializerList(AgentTable),
            default_factory_pydantic=list,
            example=[],
        )
        organiser: Optional[str] = ManyToOne(
            identifier_name="organiser_identifier",
            description="The person or organisation responsible for organising the event.",
            _serializer=AttributeSerializer("identifier"),
        )
        status: Optional[str] = ManyToOne(
            description="The status of the event.",
            identifier_name="status_identifier",
            _serializer=AttributeSerializer("name"),
            deserializer=FindByNameDeserializer(EventStatus),
            example="Planned",
        )
        mode: Optional[str] = ManyToOne(
            description="The attendance mode of event.",
            identifier_name="mode_identifier",
            _serializer=AttributeSerializer("name"),
            deserializer=FindByNameDeserializer(EventMode),
            example="Physical",
        )


event_versions = VersionedResourceCollection(
    {
        Version.V2: VersionedResource(Event),
        Version.LATEST: VersionedResource(Event),
    }
)
