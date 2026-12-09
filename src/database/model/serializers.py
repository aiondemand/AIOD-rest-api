import abc
import dataclasses
from typing import Any, TypeVar, Generic, Dict, List, Type, TYPE_CHECKING

from fastapi import HTTPException
from pydantic.utils import GetterDict
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import object_session
from sqlmodel import SQLModel, Session, select
from starlette.status import HTTP_404_NOT_FOUND

from authentication import KeycloakUser
from database.model.helper_functions import get_relationships, get_asset_by_identifier
from database.model.named_relation import NamedRelation, Taxonomy
from database.model.ai_resource.resource_table import AIResourceORM
from database.session import DbSession

if TYPE_CHECKING:
    from database.model.relationships import _ResourceRelationship
    from versioning import Version, VersionedResourceCollection


MODEL = TypeVar("MODEL", bound=SQLModel)


class Serializer(abc.ABC, Generic[MODEL]):
    """Serialization from Pydantic class to ORM class"""

    @abc.abstractmethod
    def serialize(self, model: MODEL, version: "Version | None" = None) -> Any:
        """Serialize the model, optionally using version-specific transformation.
        
        Args:
            model: The model to serialize
            version: Optional API version for version-aware serialization
        """
        pass

    def value(self, model: SQLModel, attribute_name):
        """Return the value, for most serializers just model.attribute_name"""
        return getattr(model, attribute_name)


class DeSerializer(abc.ABC, Generic[MODEL]):
    """Deserialization from ORM class to Pydantic class"""

    @abc.abstractmethod
    def deserialize(
        self, session: Session, serialized: Any, user: KeycloakUser | None = None
    ) -> int | None | MODEL | List[MODEL]:
        pass


class AttributeSerializer(Serializer):
    """Serialize by using only the value of this attribute.

    For instance, if using `AttributeSerializer('identifier')`, only the identifier of this
    object will be shown to the user."""

    def __init__(self, attribute_name: str):
        self.attribute_name = attribute_name

    def serialize(self, model: MODEL, version: "Version | None" = None) -> Any:
        return getattr(model, self.attribute_name)


class GetPathSerializer(Serializer):
    """
    Serializes to a nested path.

    E.g., dataset.has_path is serialized to dataset.ai_resource_identifier.has_path.
    """

    def __init__(self, path: str, inner_serializer: Serializer):
        self.path = path
        self.other_serializer = inner_serializer

    def serialize(self, model: MODEL, version: "Version | None" = None) -> Any:
        return self.other_serializer.serialize(model, version=version)

    def value(self, model: SQLModel, attribute_name):
        """Return the value: model.[self.path].attribute_name"""
        inner_model = getattr(model, self.path)
        return getattr(inner_model, attribute_name)


class VersionAwareAttributeSerializer(Serializer):
    """Serialize using version-specific transformation for versioned resources.
    
    This serializer applies version-specific transformations to related resources,
    ensuring that nested resources are serialized according to the requested API version.
    
    Example:
        If a Project has a coordinator (Organisation), and we're serving v2 API,
        the coordinator will be serialized using OrganisationV2Read schema.
    """

    def __init__(self, attribute_name: str, versioned_resource_collection: "VersionedResourceCollection | None" = None):
        """Initialize the version-aware serializer.
        
        Args:
            attribute_name: The attribute to extract (e.g., 'identifier')
            versioned_resource_collection: Optional collection of versioned resources
                If provided, enables full object serialization with version transformation
        """
        self.attribute_name = attribute_name
        self.versioned_resource_collection = versioned_resource_collection

    def serialize(self, model: MODEL, version: "Version | None" = None) -> Any:
        """Serialize the model using version-specific transformation if available.
        
        Args:
            model: The model to serialize
            version: The API version to use for transformation
            
        Returns:
            If versioned_resource_collection is provided and version is specified,
            returns the full object serialized with version-specific schema.
            Otherwise, returns just the attribute value (e.g., identifier).
        """
        if self.versioned_resource_collection and version:
            # Import here to avoid circular dependency
            from versioning import Version
            versioned_resource = self.versioned_resource_collection.get(version, self.versioned_resource_collection.get(Version.LATEST))
            if versioned_resource:
                return versioned_resource.orm_to_read(model)
        return getattr(model, self.attribute_name)


@dataclasses.dataclass
class FindByIdentifierDeserializer(DeSerializer[SQLModel]):
    """
    Return a list of objects based on their identifiers.
    """

    clazz: type[SQLModel]

    def deserialize(
        self, session: Session, input_: int | None, user: KeycloakUser | None = None
    ) -> SQLModel | None:
        if input_ is None:
            return None
        elif isinstance(input_, list):
            raise ValueError(
                "Expected a single value. Do you need to use "
                "FindByIdentifierDeserializerList instead?"
            )
        existing = FindByIdentifierDeserializer.deserialize_ids(self.clazz, session, [input_])
        try:
            (single_result,) = existing
        except ValueError as e:
            raise HTTPException(
                status_code=HTTP_404_NOT_FOUND,
                detail=f"Could not find {self.clazz.__name__} with identifier {input_}.",
            ) from e
        return single_result

    @staticmethod
    def deserialize_ids(clazz: type[SQLModel], session: Session, ids: list[int]):
        query = select(clazz).where(clazz.identifier.in_(ids))
        existing = session.scalars(query).all()
        ids_not_found = set(ids) - {e.identifier for e in existing}
        if any(ids_not_found):
            raise HTTPException(
                status_code=HTTP_404_NOT_FOUND,
                detail=f"Could not find {clazz.__name__} with identifiers "
                f"{', '.join([str(i) for i in ids_not_found])}.",
            )
        return existing


@dataclasses.dataclass
class FindByIdentifierDeserializerList(DeSerializer[SQLModel]):
    """
    Return a list of objects based on their identifiers.
    """

    clazz: type[SQLModel]

    def deserialize(
        self, session: Session, input_: list[int] | None, user: KeycloakUser | None = None
    ) -> list[SQLModel]:
        if isinstance(input_, int):
            raise ValueError("Expected a list. Do you need to use FindByNameDeserializer instead?")
        elif input_ is None or len(input_) == 0:
            return []
        existing = FindByIdentifierDeserializer.deserialize_ids(self.clazz, session, input_)
        return sorted(existing, key=lambda o: o.identifier)


def create_terms(
    session: Session, clazz: type[NamedRelation], names: set[str]
) -> list[NamedRelation]:
    """
    Create the terms with these names and return them.

    Another request may create a term with the same name concurrently, which makes our insert
    fail with an IntegrityError. In that case we use the term of the other request, and only
    insert the terms that are still missing. Note that the terms of the other request can only be
    read with a locking read: a regular read would not see rows that were committed after this
    transaction started.
    """
    if not names:
        return []
    try:
        with session.begin_nested():
            # Always insert in the same order: concurrent requests that insert the same terms in a
            # different order would deadlock while waiting for each other's locks.
            new_terms = [clazz(name=name) for name in sorted(names)]
            session.add_all(new_terms)
        return new_terms
    except IntegrityError:
        query = select(clazz).where(clazz.name.in_(names)).with_for_update()  # type: ignore[attr-defined]  # noqa: E501
        created_elsewhere = list(session.scalars(query).all())
        found = {term.name.casefold() for term in created_elsewhere}
        missing = {name for name in names if name.casefold() not in found}
        if missing == names:
            raise  # The conflict was not caused by a term that another request created.
        return created_elsewhere + create_terms(session, clazz, missing)


@dataclasses.dataclass
class FindByNameDeserializer(DeSerializer[NamedRelation]):
    """Deserialization of NamedRelations: uniquely identified by their name."""

    clazz: type[NamedRelation]

    def deserialize(
        self, session: Session, name: str | None, user: KeycloakUser | None = None
    ) -> int | None:
        if name is None:
            return None
        if isinstance(name, list):
            raise ValueError(
                "Expected a single value. Do you need to use FindByNameDeserializerList instead?"
            )
        if not name.strip():
            # Silently reject empty values instead of storing them as a term.
            return None
        name = name.lower()
        query = select(self.clazz).where(self.clazz.name == name)
        item = session.scalars(query).first()
        enforced_taxonomy = issubclass(self.clazz, Taxonomy) and (
            user is None or not user.is_connector
        )
        if enforced_taxonomy and (item is None or not item.official):
            raise ValueError(
                f"The term {name!r} is not part of the taxonomy for {self.clazz.__tablename__}. "
                "Please see the endpoint for the taxonomy to see a list of allowed terms."
            )
        if item is None:
            item = create_terms(session, self.clazz, {name})[0]
        return item.identifier


@dataclasses.dataclass
class FindByNameDeserializerList(DeSerializer[NamedRelation]):
    """Deserialization of NamedRelations: uniquely identified by their name."""

    clazz: type[NamedRelation]
    case_sensitive: bool = False

    def deserialize(
        self, session: Session, name: list[str] | None, user: KeycloakUser | None = None
    ) -> list[NamedRelation]:
        if name is None:
            return []
        if not isinstance(name, list):
            raise ValueError("Expected a list. Do you need to use FindByNameDeserializer instead?")
        # Empty values are silently rejected instead of being stored as a term.
        names = {n if self.case_sensitive else n.casefold() for n in name if n.strip()}
        query = select(self.clazz).where(self.clazz.name.in_(names))  # type: ignore[attr-defined]
        existing = list(session.scalars(query).all())
        if self.case_sensitive:
            # The query above is not case sensitive (MySQL default), so we filter exact matches
            existing = [e for e in existing if e.name in names]
        existing_names = {e.name if self.case_sensitive else e.name.casefold() for e in existing}
        names_not_found = names - existing_names
        enforced_taxonomy = issubclass(self.clazz, Taxonomy) and (
            user is None or not user.is_connector
        )
        if enforced_taxonomy:
            illegal_names = names_not_found | {e.name for e in existing if not e.official}
            if illegal_names:
                raise ValueError(
                    f"The terms {illegal_names!r} are not part of the taxonomy for {self.clazz.__tablename__}. "  # noqa: E501
                    "Please see the endpoint for the taxonomy to see a list of allowed terms."
                )
        new_objects = create_terms(session, self.clazz, names_not_found)
        return sorted(existing + new_objects, key=lambda o: o.identifier)


@dataclasses.dataclass
class CastDeserializer(DeSerializer[SQLModel]):
    """
    Deserialize by casting it to a class.
    """

    clazz: type[SQLModel]

    def deserialize(
        self, session: Session, serialized: Any, user: KeycloakUser | None = None
    ) -> None | SQLModel:
        if serialized is None:
            return None
        if isinstance(serialized, list):
            raise ValueError(
                "Expected a single value. Do you need to use CastDeserializerList instead?"
            )
        return self._deserialize_single_resource(serialized, session, user)

    def _deserialize_single_resource(self, serialized, session, user):
        resource = self.clazz.from_orm(serialized)
        deserialize_resource_relationships(session, self.clazz, resource, serialized, user)
        return resource


class CastDeserializerList(CastDeserializer):
    """
    Deserialize by casting it to a class.
    """

    clazz: type[SQLModel]

    def deserialize(
        self, session: Session, serialized: list | None, user: KeycloakUser | None = None
    ) -> list[SQLModel]:
        if serialized is None:
            return []
        if not isinstance(serialized, list):
            raise ValueError("Expected a list. Do you need to use CastDeserializer instead?")
        return [self._deserialize_single_resource(v, session, user) for v in serialized]


def create_getter_dict(attribute_serializers: Dict[str, Serializer], version: "Version | None" = None):
    """Based on a dictionary of `variable_name, Serializer`, generate a `getter_dict`. A
    `getter_dict` is used by Pydantic to perform serialization.

    We have added a layer of Serializers instead of directly using a getter_dict, to make it
    easier to configure the serialization per object attribute, instead of for each complete
    object.
    
    Args:
        attribute_serializers: Dictionary mapping attribute names to their serializers
        version: Optional API version for version-aware serialization
    """
    attribute_names = set(attribute_serializers.keys())

    def is_soft_deleted(item) -> bool:
        if hasattr(item, "date_deleted") and item.date_deleted:
            return True
        if isinstance(item, AIResourceORM):
            # Reuse the session the item was loaded in: serialization happens while the
            # request's session holds a connection, and opening a second session per item
            # deadlocks the connection pool under concurrent requests.
            session = object_session(item)
            if session is not None:
                clazz_, resource = get_asset_by_identifier(item.identifier, session)
                return resource.date_deleted is not None
            with DbSession() as session:
                clazz_, resource = get_asset_by_identifier(item.identifier, session)
                return resource.date_deleted is not None

        return False  # Not sure what cases are not covered here.

    class GetterDictSerializer(GetterDict):
        def get(self, key: Any, default: Any = None) -> Any:
            if key in attribute_names:
                serializer = attribute_serializers[key]
                attribute_value = serializer.value(model=self._obj, attribute_name=key)
                if attribute_value is not None:
                    # Extract version from parent model if not explicitly provided
                    effective_version = version
                    if effective_version is None and hasattr(self._obj, '__dict__'):
                        effective_version = self._obj.__dict__.get('_api_version')
                    
                    if isinstance(attribute_value, list):
                        return [
                            serializer.serialize(v, version=effective_version)
                            for v in attribute_value
                            if not is_soft_deleted(v)
                        ]
                    if is_soft_deleted(attribute_value):
                        return None
                    return serializer.serialize(attribute_value, version=effective_version)
            return super().get(key, default)

    return GetterDictSerializer


def deserialize_resource_relationships(  # noqa: C901
    session: Session,
    resource_class: Type[SQLModel],
    resource: SQLModel,
    resource_create_instance: SQLModel,
    user: KeycloakUser | None = None,
):
    """After deserialization of a resource, this function will deserialize all it's related
    objects in place."""
    if not hasattr(resource_class, "RelationshipConfig") or resource_create_instance is None:
        return

    relationships = get_relationships(resource_class)
    for attribute, relationship in relationships.items():
        if relationship.deserialized_path is not None:
            continue

        # Attribute represents an object
        if (
            isinstance(relationship.deserializer, CastDeserializer)
            and hasattr(resource, attribute)
            and getattr(resource, attribute)
        ):
            deserialize_object_relationship(
                session, resource, resource_create_instance, attribute, relationship, user
            )
            continue

        # Attribute is automatically created if not present, modified otherwise
        if relationship.include_in_create:
            new_value = getattr(resource_create_instance, attribute)
            if new_value is None and relationship.default_factory_orm is not None:
                # e.g. .aiod_entry, which should be generated if it's not present
                relation = relationship.default_factory_orm(type_=resource_class.__tablename__)
                session.add(relation)
                session.flush()
                new_value = relation
            elif new_value is not None and relationship.deserializer is not None:
                new_value = relationship.deserializer.deserialize(session, new_value, user)
            setattr(resource, relationship.attribute(attribute), new_value)
            continue

        # This attribute is not included in the "create instance". In other words,
        # it is not part of the json specified in a POST or PUT request. Examples are
        # Dataset.asset_identifier. This identifier is assigned by the AIoD platform,
        # not by the user.
        if getattr(resource, attribute) is not None:
            # The attribute is already set (so this is a PUT request). Keep existing value
            continue

        if relationship.default_factory_orm is None:
            continue

        if not hasattr(relationship, "identifier_name"):
            raise ValueError()

        relation = relationship.default_factory_orm(type_=resource_class.__tablename__)
        session.add(relation)
        session.flush()

        setattr(resource, attribute, relation)
        setattr(resource, relationship.identifier_name, relation.identifier)

    for attribute, relationship in relationships.items():
        if relationship.deserialized_path is None:
            continue

        new_value = getattr(resource_create_instance, attribute)
        if relationship.deserializer:
            new_value = relationship.deserializer.deserialize(session, new_value, user)

        # e.g., AIResourceORM for has_part of case_study, relevant_resource, ..
        inner_model = getattr(resource, relationship.deserialized_path)
        setattr(inner_model, attribute, new_value)


def deserialize_object_relationship(
    session,
    resource,
    resource_create_instance,
    attribute,
    relationship: "_ResourceRelationship",
    user: KeycloakUser | None = None,
):
    """
    In place deserialization of an object relationship (a relationship to an object that is
    completely present in the json, instead of linked using an identifier).

    e.g., AIoDEntry or AIoDResource.
    """
    children = getattr(resource, attribute)
    children_create = getattr(resource_create_instance, attribute)
    if not isinstance(children, list):
        if children_create is None and relationship.default_factory_orm is None:
            # A PUT replaces the whole resource: a nested object that is null or left out is
            # removed. Not for objects the server creates itself, such as the aiod_entry.
            setattr(resource, attribute, None)
            session.delete(children)
            return
        children = [children]
        children_create = [children_create]
    child_class = type(children[0])
    for child, child_create in zip(children, children_create, strict=False):
        for child_attribute in child_class.schema()["properties"]:
            if hasattr(child_create, child_attribute):
                child_value = getattr(child_create, child_attribute)
                setattr(child, child_attribute, child_value)
        deserialize_resource_relationships(session, child_class, child, child_create, user)
    n_create = len(children_create)
    for child in children[n_create:]:
        session.delete(child)
    n_existing = len(children)
    for child_create in children_create[n_existing:]:
        child = child_class.from_orm(child_create)
        deserialize_resource_relationships(session, child_class, child, child_create, user)
        children.append(child)
