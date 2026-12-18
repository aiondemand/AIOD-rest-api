import logging

import sqlalchemy.exc
from fastapi import APIRouter, Depends, HTTPException
from typing import List, cast
from sqlalchemy.sql.operators import is_
from sqlmodel import Session, select, Field, SQLModel

from authentication import KeycloakUser, get_user_or_raise
from database.session import get_session
from database.authorization import register_user
from database.model.bookmark.bookmark import Bookmark
from database.model.concept.concept import AIoDConcept
from http import HTTPStatus
from datetime import datetime

from dependencies.pagination import PaginationParams
from database.model.helper_functions import get_asset_type_by_abbreviation
from routers.resource_router import raise_if_cannot_read
from versioning import Version


logger = logging.getLogger(__name__)


class BookmarkRead(SQLModel):
    resource_identifier: str = Field(description="The identifier of the resource being bookmarked.")
    created_at: datetime = Field(
        description="The time when the bookmark was created in ISO 8601 format."
    )

    class Config:
        json_encoders = {datetime: lambda dt: dt.isoformat()}


def create(url_prefix: str = "", version: Version = Version.LATEST) -> APIRouter:
    router = APIRouter()
    path = "/bookmarks"

    @router.get(
        path,
        tags=["User"],
        description="Return all your bookmarks.",
        response_model=List[BookmarkRead],
    )
    def list_bookmarks(
        pagination: PaginationParams,
        user: KeycloakUser = Depends(get_user_or_raise),  # noqa: B008
        session: Session = Depends(get_session),  # noqa: B008
    ) -> List[BookmarkRead]:
        stmt = (
            select(Bookmark)
            .where(Bookmark.user_identifier == user._subject_identifier)
            .order_by(Bookmark.created_at)
            .offset(pagination.offset)
            .limit(pagination.limit)
        )
        return session.exec(stmt).all()

    @router.post(
        path,
        tags=["User"],
        response_model=BookmarkRead,
        description="Add the asset to the logged-in user's bookmarks. "
        "If it was already bookmarked, return the existing bookmark. "
        "Only assets that the user can read can be bookmarked.",
        status_code=HTTPStatus.OK,
    )
    def create_bookmark(
        resource_identifier: str,
        user: KeycloakUser = Depends(get_user_or_raise),  # noqa: B008
        session: Session = Depends(get_session),  # noqa: B008
    ) -> BookmarkRead:
        asset = _get_asset_or_none(resource_identifier, session)
        if asset is None:
            raise HTTPException(
                status_code=HTTPStatus.NOT_FOUND,
                detail=f"Resource {resource_identifier} does not exist.",
            )
        raise_if_cannot_read(asset.aiod_entry, user)

        register_user(user, session)
        try:
            bookmark = Bookmark(
                user_identifier=user._subject_identifier,
                resource_identifier=resource_identifier,
            )
            session.add(bookmark)
            session.commit()
        except sqlalchemy.exc.IntegrityError as e:
            session.rollback()
            # Most likely there is an error here because the bookmark already exists.
            bookmark = session.get(Bookmark, (user._subject_identifier, resource_identifier))
            if not bookmark:
                logger.warning(f"Unexpected error creating bookmark: {e}")
                raise HTTPException(  # noqa: B904
                    status_code=HTTPStatus.INTERNAL_SERVER_ERROR,
                    detail=f"Unexpected error creating bookmark ({user}, {resource_identifier!r}): {e}",  # noqa: E501
                )
        return cast(BookmarkRead, bookmark)

    @router.delete(
        path,
        tags=["User"],
        description="Delete a bookmark for the logged-in user by resource identifier."
        "Also returns HTTP status code OK (200) if no such bookmark existed.",
        status_code=HTTPStatus.OK,
    )
    def delete_bookmark(
        resource_identifier: str,
        user: KeycloakUser = Depends(get_user_or_raise),  # noqa: B008
        session: Session = Depends(get_session),  # noqa: B008
    ):
        bookmark = session.get(Bookmark, (user._subject_identifier, resource_identifier))
        if bookmark:
            session.delete(bookmark)
            session.commit()
        return None

    return router


def _get_asset_or_none(identifier: str, session: Session) -> AIoDConcept | None:
    """Return the asset of any type with this identifier, or None if it is unknown or deleted."""
    asset_type = get_asset_type_by_abbreviation().get(identifier.split("_")[0], None)
    if asset_type is None:
        return None
    query = select(asset_type).where(
        asset_type.identifier == identifier,
        is_(asset_type.date_deleted, None),
    )
    return session.exec(query).first()
