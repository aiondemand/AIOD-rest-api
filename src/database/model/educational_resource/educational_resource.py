from typing import Optional
from sqlmodel import Field, Relationship

from database.model.agent.language import Language
from database.model.agent.location import Location, LocationORM
from database.model.ai_resource.resource import AIResource, AIResourceBase
from database.model.ai_resource.text import TextORM, Text
from database.model.educational_resource.access_mode import AccessMode
from database.model.educational_resource.educational_resource_type import EducationalResourceType
from database.model.educational_resource.pace import Pace
from database.model.educational_resource.prerequisite import Prerequisite
from database.model.educational_resource.target_audience import TargetAudience
from database.model.field_length import NORMAL
from database.model.helper_functions import many_to_many_link_factory
from database.model.relationships import ManyToOne, ManyToMany, OneToOne
from database.model.serializers import (
    AttributeSerializer,
    FindByNameDeserializer,
    CastDeserializer,
    CastDeserializerList,
    FindByNameDeserializerList,
)
from database.model.named_relation import create_taxonomy
from versioning import VersionedResource, Version, VersionedResourceCollection


EducationalLevel = create_taxonomy(
    class_name="EducationalLevel",
    table_name="educational_level",
    plural_name="educational levels",
)

EducationalCompetency = create_taxonomy(
    class_name="EducationalCompetency",
    table_name="educational_competency",
    plural_name="educational competencies",
)

LearningMode = create_taxonomy(
    class_name="LearningMode",
    table_name="learning_mode",
    plural_name="learning modes",
)


class EducationalResourceBase(AIResourceBase):
    time_required: str | None = Field(
        description="An approximate or recommendation of the time required to use or complete the "
        "educational resource.",
        max_length=NORMAL,
        schema_extra={"example": "2 months"},
    )


class EducationalResource(EducationalResourceBase, AIResource, table=True):  # type: ignore [call-arg]
    __tablename__ = "educational_resource"
    __abbreviation__ = "edu"
    __plural__ = "educational resources"

    type_identifier: int | None = Field(
        foreign_key=EducationalResourceType.__tablename__ + ".identifier"
    )
    type: Optional[EducationalResourceType] = Relationship()
    pace_identifier: int | None = Field(foreign_key=Pace.__tablename__ + ".identifier")
    pace: Optional[Pace] = Relationship()
    access_mode: list[AccessMode] = Relationship(
        link_model=many_to_many_link_factory(
            table_from="educational_resource",
            table_to=AccessMode.__tablename__,
            from_identifier_type=str,
        )
    )

    content_identifier: int | None = Field(
        index=True,
        foreign_key="text.identifier",
        description="Alternative for using .distributions[*].content_url, to make it easier to add "
        "textual content. ",
    )
    content: TextORM | None = Relationship(
        sa_relationship_kwargs={"foreign_keys": "[EducationalResource.content_identifier]"}
    )
    educational_level: list[EducationalLevel] = Relationship(  # type: ignore[valid-type]
        link_model=many_to_many_link_factory(
            table_from="educational_resource",
            table_to=EducationalLevel.__tablename__,
            from_identifier_type=str,
        )
    )
    required_competency_level_identifier: int | None = Field(
        foreign_key=f"{EducationalCompetency.__tablename__}.identifier",
        description="The required competency level for engaging with this resource.",
    )
    required_competency_level: EducationalCompetency | None = Relationship()  # type: ignore[valid-type]
    in_language: list[Language] = Relationship(  # type: ignore[valid-type]
        link_model=many_to_many_link_factory(
            table_from="educational_resource",
            table_to=Language.__tablename__,
            from_identifier_type=str,
        )
    )
    location: list[LocationORM] = Relationship(
        link_model=many_to_many_link_factory(
            "educational_resource", LocationORM.__tablename__, from_identifier_type=str
        )
    )
    prerequisite: list[Prerequisite] = Relationship(
        link_model=many_to_many_link_factory(
            "educational_resource", Prerequisite.__tablename__, from_identifier_type=str
        )
    )
    target_audience: list[TargetAudience] = Relationship(
        link_model=many_to_many_link_factory(
            table_from="educational_resource",
            table_to=TargetAudience.__tablename__,
            from_identifier_type=str,
        )
    )

    class RelationshipConfig(AIResource.RelationshipConfig):
        type: Optional[str] = ManyToOne(
            description="The type of educational resource.",
            identifier_name="type_identifier",
            _serializer=AttributeSerializer("name"),
            deserializer=FindByNameDeserializer(EducationalResourceType),
            example="presentation",
        )
        pace: Optional[str] = ManyToOne(
            description="The high-level study schedule available for this educational resource. "
            '"self-paced" is mostly used for MOOCS, Tutorials and short courses '
            'without interactive elements; "scheduled" is used for scheduled courses '
            "with interactive elements that is not a full-time engagement; "
            '"full-time" is used for programmes or intensive courses that require a '
            "full-time engagement from the student.",
            identifier_name="pace_identifier",
            _serializer=AttributeSerializer("name"),
            deserializer=FindByNameDeserializer(Pace),
            example="full-time",
        )
        access_mode: list[str] = ManyToMany(
            description="The primary mode of accessing this educational resource.",
            _serializer=AttributeSerializer("name"),
            deserializer=FindByNameDeserializerList(AccessMode),
            example=["textual"],
            default_factory_pydantic=list,
        )
        content: Optional[Text] = OneToOne(
            description="The text of the educational resource, if it is not available "
            "through a link.",
            deserializer=CastDeserializer(TextORM),
            on_delete_trigger_deletion_by="content_identifier",
        )
        educational_level: list[str] = ManyToMany(
            description="The level or levels of education for which this resource is intended.",
            _serializer=AttributeSerializer("name"),
            deserializer=FindByNameDeserializerList(EducationalLevel),
            example=["Bachelor’s or equivalent level", "primary education"],
            default_factory_pydantic=list,
        )
        required_competency_level: Optional[str] = ManyToOne(
            description="The required competency level for engaging with this resource.",
            identifier_name="required_competency_level_identifier",
            _serializer=AttributeSerializer("name"),
            deserializer=FindByNameDeserializer(EducationalCompetency),
            example="intermediate",
        )
        in_language: list[str] = ManyToMany(
            description="The language(s) of the educational resource, in ISO639-3.",
            _serializer=AttributeSerializer("name"),
            deserializer=FindByNameDeserializerList(Language),
            example=["Catalan"],
            default_factory_pydantic=list,
        )
        location: list[Location] = ManyToMany(
            description="Where the educational resource is given, for in-person teaching.",
            deserializer=CastDeserializerList(LocationORM),
            default_factory_pydantic=list,
        )
        prerequisite: list[str] = ManyToMany(
            description="Minimum or recommended requirements to make use of this "
            "educational resource.",
            _serializer=AttributeSerializer("name"),
            deserializer=FindByNameDeserializerList(Prerequisite),
            example=[
                "undergraduate knowledge of statistics",
                "graduate knowledge of linear algebra",
            ],
            default_factory_pydantic=list,
            on_delete_trigger_orphan_deletion=lambda: [
                "educational_resource_edu_prerequisite_link"
            ],
        )
        target_audience: list[str] = ManyToMany(
            description="The intended users of this educational resource.",
            _serializer=AttributeSerializer("name"),
            deserializer=FindByNameDeserializerList(TargetAudience),
            example=[
                "professionals",
                "students in higher education",
                "teachers in secondary school",
            ],
            default_factory_pydantic=list,
        )


educational_resource_versions = VersionedResourceCollection(
    {
        Version.V2: VersionedResource(EducationalResource),
        Version.LATEST: VersionedResource(EducationalResource),
    }
)
