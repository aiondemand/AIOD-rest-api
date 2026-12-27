import re
from http import HTTPStatus
from typing import List

from fastapi import APIRouter, Depends, HTTPException, Path
from pydantic import create_model, Field
from sqlalchemy import or_, select
from sqlmodel import Session

from dependencies.pagination import PaginationParams
from dependencies.sorting import SortingParams, SortDirection, Sort
from routers.resource_routers import versioned_routers
from authentication import (
    KeycloakUser,
    get_user_by_sub,
    get_user_by_username,
    get_user_or_raise,
)
from database.authorization import Permission, PermissionType
from database.session import get_session
from database.model.concept.aiod_entry import AIoDEntryORM
from database.model.concept.concept import AIoDConcept
from database.model.helper_functions import non_abstract_subclasses
from routers.helper_functions import get_all_read_classes
from versioning import Version


def create(url_prefix: str, version: Version) -> APIRouter:
    router = APIRouter()

    # We define a custom response class here to ensure all the asset
    # types are included, and the (schema) documentation is generated.
    # It also makes sure assets are deserialized the same way as
    # direct access would have.
    suffix = version.prefix.capitalize()
    Catalogue = create_model(
        f"Catalogue{suffix}",
        **{
            asset_type: (List[asset_read_class], Field())  # type: ignore[valid-type]
            for asset_type, asset_read_class in get_all_read_classes(version).items()
        },
    )

    resources_for_user_description = "Return all assets for which you have administrator rights."
    if version == Version.V2:
        resources_for_user_description += (
            " For backwards compatibility reasons, if `limit=10` no limit is applied."
            " In V3 and later, the default limit of 10 is respected."
        )

    @router.get(
        "/user/resources",
        description=resources_for_user_description,
        tags=["User"],
        response_model=Catalogue,
    )
    def get_versioned_resources_for_user(
        pagination: PaginationParams,
        sorting: SortingParams,
        user: KeycloakUser = Depends(get_user_or_raise),  # noqa: B008
        session: Session = Depends(get_session),  # noqa: B008
    ) -> dict[str, list[AIoDConcept]]:
        return _resources_response(user, session, pagination, sorting)

    @router.get(
        "/user/{user}/resources",
        description="Return all assets for which the given user has administrator rights. "
        "The user can be identified by their username or subject identifier. "
        "Requires platform administrator rights.",
        tags=["User"],
        response_model=Catalogue,
    )
    def get_versioned_resources_of_other_user(
        pagination: PaginationParams,
        sorting: SortingParams,
        user: str = Path(  # noqa: B008
            description="The username or subject identifier of the user.",
            examples=["jsmith01", "4a80f256-3928-4cfa-ba66-5e22bb36fc01"],
        ),
        current_user: KeycloakUser = Depends(get_user_or_raise),  # noqa: B008
        session: Session = Depends(get_session),  # noqa: B008
    ) -> dict[str, list[AIoDConcept]]:
        if not current_user.is_admin:
            raise HTTPException(
                status_code=HTTPStatus.FORBIDDEN,
                detail="You are not allowed to see the resources of other users.",
            )
        other = _resolve_user(user)
        if other is None:
            raise HTTPException(
                status_code=HTTPStatus.NOT_FOUND,
                detail=f"User with name {user!r} not found.",
            )
        return _resources_response(other, session, pagination, sorting)

    def _resources_response(
        user: KeycloakUser,
        session: Session,
        pagination: PaginationParams,
        sorting: SortingParams,
    ) -> dict[str, list[AIoDConcept]]:
        limit: int | None = pagination.limit
        if limit == 10 and version == Version.V2:
            limit = None

        resources = _get_resources_for_user(
            user,
            session,
            offset=pagination.offset,
            limit=limit,
            sort_by=sorting.sort,
            sort_direction=sorting.direction,
        )
        all_assets = [asset for assets in resources.values() for asset in assets]
        for resource in [a for a in all_assets if hasattr(a, "media")]:
            for media in resource.media:
                media.binary_blob = None

        orm_to_read = {
            r.resource_class.__tablename__: r.orm_to_read
            for r in versioned_routers.get(version, [])
        }

        # Assets are already sorted by _get_resources_for_user, just transform them
        return {
            asset_name: [orm_to_read[asset_name](asset) for asset in assets]
            for asset_name, assets in resources.items()
        }

    return router


# A Keycloak subject identifier (uuid), as opposed to a username.
_SUB_PATTERN = r"\S{8}(-\S{4}){3}-\S{12}"


def _resolve_user(user: str) -> KeycloakUser | None:
    """Look up a user by their subject identifier, or by their username."""
    if re.match(_SUB_PATTERN, user):
        return get_user_by_sub(user)
    return get_user_by_username(user)


def _get_resources_for_user(
    user: KeycloakUser,
    session: Session,
    *,
    offset: int = 0,
    limit: int | None = None,
    sort_by: Sort = Sort.DATE_MODIFIED,
    sort_direction: SortDirection = SortDirection.DESC,
) -> dict[str, list[AIoDConcept]]:
    asset_types = list(non_abstract_subclasses(AIoDConcept))
    # Deleted assets keep their entry, so exclude them here to not count them for the pagination.
    has_active_asset = or_(
        *(
            select(asset_type.identifier)
            .where(asset_type.aiod_entry_identifier == AIoDEntryORM.identifier)
            .where(asset_type.date_deleted.is_(None))
            .exists()
            for asset_type in asset_types
        )
    )
    # "Ownership" is currently equivalent to having ADMIN permissions
    sort_attribute = getattr(AIoDEntryORM, sort_by.lower())
    sort = sort_attribute.asc() if sort_direction == SortDirection.ASC else sort_attribute.desc()
    stmt = (
        select(AIoDEntryORM)
        .join(Permission.aiod_entry)
        .where(
            Permission.user_identifier == user._subject_identifier,
            Permission.type_ == PermissionType.ADMIN,
            has_active_asset,
        )
        .order_by(sort, AIoDEntryORM.identifier.asc())  # type: ignore[attr-defined]
        .offset(offset)
    )
    if limit:
        stmt = stmt.limit(limit)
    entries = session.scalars(stmt).all()

    # Create a mapping of entry_identifier -> sort_order to preserve database ordering
    entry_order = {entry.identifier: idx for idx, entry in enumerate(entries)}
    assets_to_fetch = list(entry_order.keys())

    # We have AIoD entries, but want their respective asset information (e.g. publication).
    # We lack the information about what the type of the asset is, so unfortunately we
    # have to check all tables:
    found_assets: dict[str, list[AIoDConcept]] = {type_.__tablename__: [] for type_ in asset_types}

    for asset_type in asset_types:
        query = (
            select(asset_type)
            .where(asset_type.aiod_entry_identifier.in_(assets_to_fetch))
            .where(asset_type.date_deleted.is_(None))
        )
        assets = session.scalars(query).all()

        # Sort assets by the original database order before adding to results
        sorted_assets = sorted(
            assets, key=lambda asset: entry_order.get(asset.aiod_entry_identifier, float("inf"))
        )
        found_assets[asset_type.__tablename__] = sorted_assets

        if sum(map(len, found_assets.values())) == len(assets_to_fetch):
            break

    return found_assets
