import abc
import logging
from typing import TypeVar, Generic, Any, Type, Literal, Annotated, TypeAlias, Callable

from elasticsearch import NotFoundError, TransportError
from fastapi import APIRouter, HTTPException, Query
from pydantic import BaseModel
from pydantic.generics import GenericModel
from sqlmodel import SQLModel, select, Field
from starlette import status

from database.model.concept.aiod_entry import AIoDEntryRead, EntryStatus
from database.model.concept.concept import AIoDConcept
from database.model.platform.platform import Platform
from database.session import DbSession
from error_handling import as_http_exception
from database.model.help_versions import get_versioned_resource
from versioning import Version
from .helper_functions import GET_IMAGE_DESCRIPTION, remove_image_bytes
from .link_visibility import hide_unpublished_links
from .search_routers.elasticsearch import ElasticsearchSingleton

LIMIT_MAX = 1000

RESOURCE = TypeVar("RESOURCE", bound=AIoDConcept)
RESOURCE_READ = TypeVar("RESOURCE_READ", bound=BaseModel)


class SearchResult(GenericModel, Generic[RESOURCE_READ]):
    total_hits: int = Field(description="The total number of results.")
    resources: list[RESOURCE_READ] = Field(description="The resources matching the search query.")
    limit: int = Field(
        description="The maximum number of returned results, as specified in the input."
    )
    offset: int = Field(description="The offset, as specified in the input.")


class SearchRouter(Generic[RESOURCE], abc.ABC):
    """
    Providing search functionality in ElasticSearch
    """

    @property
    @abc.abstractmethod
    def es_index(self) -> str:
        """The name of the elasticsearch index"""

    @property
    @abc.abstractmethod
    def resource_name_plural(self) -> str:
        """The name of the resource (plural)"""

    @property
    def key_translations(self) -> dict[str, str]:
        """If an attribute is called differently in elasticsearch than in our
        metadata model, you can define a translation dictionary here. The key
        should be the name in elasticsearch, the value the name in our data
        model."""
        return {}

    @property
    @abc.abstractmethod
    def resource_class(self) -> RESOURCE:
        """The resource class"""

    @property
    def global_indexed_fields(self) -> set[str]:
        """The set of indexed fields that are mandatory for every entity"""
        return {"name", "description_plain", "description_html"}

    @property
    def extra_indexed_fields(self) -> set[str]:
        """The set of other indexed fields in addition to the global ones"""
        return set()

    @property
    def indexed_fields(self) -> set[str]:
        """The set of indexed fields"""
        return set.union(self.global_indexed_fields, self.extra_indexed_fields)

    @property
    def linked_fields(self) -> set[str]:
        """The set of linked fields (those with aiod 'link' relations)"""
        return set()

    def create(self, url_prefix: str, version: Version) -> APIRouter:  # noqa: C901
        router = APIRouter()
        versioned_resource = get_versioned_resource(self.resource_class, version)
        read_class = versioned_resource.resource_class_read  # type: ignore
        indexed_fields: TypeAlias = Literal[tuple(self.indexed_fields)]  # type: ignore

        @router.get(
            f"/search/{self.resource_name_plural}",
            tags=["search"],
            description=f"""Search for {self.resource_name_plural}.""",
        )
        def search(  # noqa: C901
            search_query: Annotated[
                str,
                Query(
                    description="The text to find. It is used in an ElasticSearch match query.",
                    examples=["Name of the resource"],
                ),
            ],
            exact_match: Annotated[
                bool,
                Query(
                    description="If true, it searches for an exact match.",
                ),
            ] = False,
            search_fields: Annotated[
                list[indexed_fields] | None,
                Query(
                    description="Search in these fields. If empty, the query will be matched "
                    "against all fields. Do not use the '--' option in Swagger, it is a Swagger "
                    "artifact.",
                ),
            ] = None,
            platforms: Annotated[
                list[str] | None,
                Query(
                    description="Search for resources of these platforms. If empty, results from "
                    "all platforms will be returned.",
                    examples=["huggingface", "openml"],
                ),
            ] = None,
            date_modified_after: Annotated[
                str | None,
                Query(
                    description="Search for resources modified after this date "
                    "(yyyy-mm-dd, inclusive).",
                    pattern="[0-9][0-9][0-9][0-9]-[0-9][0-9]-[0-9][0-9]",
                    examples=["2023-01-01"],
                ),
            ] = None,
            date_modified_before: Annotated[
                str | None,
                Query(
                    description="Search for resources modified before this date "
                    "(yyyy-mm-dd, not inclusive).",
                    pattern="[0-9][0-9][0-9][0-9]-[0-9][0-9]-[0-9][0-9]",
                    examples=["2023-01-01"],
                ),
            ] = None,
            date_made_public_after: Annotated[
                str | None,
                Query(
                    description="Search for resources made public (PUBLISHED) after this date "
                    "(yyyy-mm-dd, inclusive).",
                    pattern="[0-9][0-9][0-9][0-9]-[0-9][0-9]-[0-9][0-9]",
                    examples=["2023-01-01"],
                ),
            ] = None,
            date_changed_after: Annotated[
                str | None,
                Query(
                    description="Search for resources that were modified or made public after "
                    "this date (yyyy-mm-dd, inclusive). `date_modified_after` and "
                    "`date_made_public_after` together only return the resources that match "
                    "both.",
                    pattern="[0-9][0-9][0-9][0-9]-[0-9][0-9]-[0-9][0-9]",
                    examples=["2023-01-01"],
                ),
            ] = None,
            sort_by_id: Annotated[
                bool,
                Query(
                    description="If true, the results are sorted by id."
                    "By default they are sorted by best score.",
                ),
            ] = False,
            limit: Annotated[int, Query(ge=1, le=LIMIT_MAX)] = 10,
            offset: Annotated[int, Query(ge=0)] = 0,
            get_all: Annotated[
                bool,
                Query(
                    description="If true, a request to the database is made to retrieve all data. "
                    "If false, only the indexed information is returned.",
                ),
            ] = False,
            get_image: Annotated[
                bool,
                Query(description=GET_IMAGE_DESCRIPTION + " Only used with `get_all=true`."),
            ] = False,
        ):
            try:
                with DbSession() as session:
                    query = select(Platform)
                    database_platforms = session.scalars(query).all()
                    platform_names = {p.name for p in database_platforms}
            except Exception as e:
                raise as_http_exception(e)  # noqa: B904

            if platforms and not set(platforms).issubset(platform_names):
                raise HTTPException(
                    status_code=status.HTTP_400_BAD_REQUEST,
                    detail=f"The available platforms are: {platform_names}",
                )

            fields = search_fields if search_fields else self.indexed_fields
            query_matches: list[dict[str, dict[str, str | dict[str, str]]]] = []
            if exact_match:
                query_matches = [
                    {"match": {f: {"query": search_query, "operator": "and"}}} for f in fields
                ]
            else:
                query_matches = [{"match": {f: search_query}} for f in fields]
            query = {"bool": {"should": query_matches, "minimum_should_match": 1}}
            must_clause = []
            if platforms:
                platform_matches = [{"match": {"platform": p}} for p in platforms]
                must_clause.append(
                    {"bool": {"should": platform_matches, "minimum_should_match": 1}}
                )
            if date_modified_after or date_modified_before:
                date_range = {}
                if date_modified_after:
                    date_range["gte"] = date_modified_after
                if date_modified_before:
                    date_range["lt"] = date_modified_before
                must_clause.append({"range": {"date_modified": date_range}})
            if date_made_public_after:
                date_range = {"gte": date_made_public_after}
                must_clause.append({"range": {"date_made_public": date_range}})
            if date_changed_after:
                # Modified or made public, like `date_changed_after` of the resource lists.
                date_range = {"gte": date_changed_after}
                changed = [
                    {"range": {"date_modified": date_range}},
                    {"range": {"date_made_public": date_range}},
                ]
                must_clause.append({"bool": {"should": changed, "minimum_should_match": 1}})
            if must_clause:
                query["bool"]["must"] = must_clause
            sort: dict[str, str | dict[str, str]] = {}
            if sort_by_id:
                sort = {"identifier": "asc"}
            else:
                sort = {"_score": {"order": "desc"}}

            try:
                result = ElasticsearchSingleton().client.search(
                    index=self.es_index, query=query, from_=offset, size=limit, sort=sort
                )
            except NotFoundError as e:
                if e.error != "index_not_found_exception":
                    raise
                # Logstash creates an index when it indexes the first asset of its type: no
                # index means that no asset of this type is published (yet).
                logging.warning(f"Elasticsearch has no index {self.es_index!r}: no results.")
                result = {"hits": {"total": {"value": 0}, "hits": []}}
            except TransportError as e:
                raise HTTPException(
                    status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                    detail="Search is not available at the moment. Please try again later.",
                ) from e
            total_hits = result["hits"]["total"]["value"]
            resources: list[read_class] = []  # type: ignore[valid-type]
            if get_all:
                identifiers = [hit["_source"]["identifier"] for hit in result["hits"]["hits"]]
                resources = self._db_query(
                    versioned_resource.orm_to_read,
                    self.resource_class,
                    identifiers,
                    get_image=get_image,
                )
            else:
                resources = [
                    self._cast_resource(read_class, hit["_source"])
                    for hit in result["hits"]["hits"]
                ]
            return SearchResult[read_class](  # type: ignore[valid-type]
                total_hits=total_hits,
                resources=resources,
                limit=limit,
                offset=offset,
            )

        return router

    def _db_query(
        self,
        orm_to_read: Callable[[Type[AIoDConcept]], Type[SQLModel]],
        resource_class: RESOURCE,
        identifiers: list[str],
        *,
        get_image: bool = False,
    ) -> list[SQLModel]:
        try:
            with DbSession() as session:
                filter_ = resource_class.identifier.in_(identifiers)  # type: ignore[attr-defined]
                query = select(resource_class).where(filter_)
                resources = session.scalars(query).all()
                identifiers_found = {resource.identifier for resource in resources}
                identifiers_missing = set(identifiers) - identifiers_found
                if identifiers_missing:
                    raise HTTPException(
                        status_code=status.HTTP_404_NOT_FOUND,
                        detail="Some resources, with identifiers "
                        f"{', '.join(map(str, identifiers_missing))}, could not be found in "
                        "the database.",
                    )
                resources_read = [orm_to_read(resource) for resource in resources]
                # Search only returns published assets, and has no user: show the links as
                # they are shown to anyone.
                hide_unpublished_links(session, resources_read, user=None)
                if not get_image:
                    remove_image_bytes(resources_read)
                return resources_read
        except Exception as e:
            raise as_http_exception(e)  # noqa: B904

    def _cast_resource(
        self, read_class: Type[SQLModel], resource_dict: dict[str, Any]
    ) -> Type[RESOURCE]:
        kwargs = {
            self.key_translations.get(key, key): val
            for key, val in resource_dict.items()
            if key != "type" and not key.startswith("@") and key not in self.linked_fields
        }
        resource = read_class(**kwargs)
        resource.aiod_entry = AIoDEntryRead(
            date_modified=resource_dict["date_modified"],
            # Missing in documents that were indexed before the field was added to the index.
            date_made_public=resource_dict.get("date_made_public"),
            # ES should only ever index PUBLISHED assets, so we can set it directly.
            status=resource_dict.get("status", EntryStatus.PUBLISHED),
        )
        resource.description = {
            "plain": resource_dict["description_plain"],
            "html": resource_dict["description_html"],
        }
        for linked_field in self.linked_fields:
            if resource_dict[linked_field]:
                setattr(resource, linked_field, resource_dict[linked_field].split(","))
        return resource
