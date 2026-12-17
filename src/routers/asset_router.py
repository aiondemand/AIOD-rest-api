import re
from http import HTTPStatus
from fastapi import APIRouter, Depends, HTTPException, Body, Query
from sqlmodel import Session, select
import logging

from authentication import (
    KeycloakUser,
    get_user_or_none,
    get_user_or_raise,
    get_user_by_username,
    get_user_by_sub,
)
from database.authorization import user_can_administer, set_permission, Permission, register_user
from database.session import get_session
from database.model.helper_functions import get_asset_by_identifier
from routers.helper_functions import GET_IMAGE_DESCRIPTION, remove_image_bytes
from routers.link_visibility import hide_unpublished_links
from routers.resource_router import raise_if_cannot_read
from routers.resource_routers import versioned_routers
from database.authorization import PermissionType
from versioning import Version

logger = logging.getLogger(__file__)


def create(url_prefix: str = "", version: Version = Version.LATEST) -> APIRouter:  # noqa: C901
    router = APIRouter()

    @router.post(
        "/assets/permissions",
        tags=["Assets"],
        description="Manage permissions that a user has for an asset.",
    )
    def add_or_update_permission(
        asset_identifier: str = Body(
            description="The identifier of the asset for which to update the permission."
        ),
        user: str = Body(
            description="The username or subject identifier of the user.",
            examples=["jsmith01", "4a80f256-3928-4cfa-ba66-5e22bb36fc01"],
        ),
        permission_type: PermissionType | None = Body(  # noqa: B008
            description="The permission to add for the user. "
            "If not set, their permissions will be removed.",
            default=None,
        ),
        session: Session = Depends(get_session),  # noqa: B008
        current_user: KeycloakUser = Depends(get_user_or_raise),  # noqa: B008
    ):
        _, resource = get_asset_by_identifier(asset_identifier, session)
        if not user_can_administer(current_user, resource.aiod_entry):
            raise HTTPException(
                status_code=HTTPStatus.FORBIDDEN,
                detail=f"You are not allowed to update permissions for asset {asset_identifier}.",
            )
        sub_pattern = r"\S{8}(-\S{4}){3}-\S{12}"
        if re.match(sub_pattern, user):
            other = KeycloakUser(name="unknown", roles=set(), _subject_identifier=user)
        else:
            other = get_user_by_username(user)  # type: ignore[assignment]
        if not other:
            raise HTTPException(
                status_code=HTTPStatus.NOT_FOUND,
                detail=f"User with name {user!r} not found.",
            )

        register_user(other, session)  # Should be replaced by KC pushing to REST API
        if other._subject_identifier == current_user._subject_identifier:
            # This request is more likely to be an accident than on purpose.
            # Additionally, we do not want to allow people to accidentally remove all
            # administrators from an asset which this restriction ensures.
            raise HTTPException(
                status_code=HTTPStatus.UNPROCESSABLE_ENTITY,
                detail="You cannot change permissions that pertain to yourself.",
            )
        if permission_type:
            set_permission(other, resource.aiod_entry, session, type_=permission_type)
            session.commit()
        else:
            key = {
                "user_identifier": other._subject_identifier,
                "aiod_entry_identifier": resource.aiod_entry.identifier,
            }
            permission = session.get(Permission, key)
            if permission:
                session.delete(permission)
                session.commit()

    @router.get(
        "/assets/permissions/{identifier}",
        tags=["Assets"],
        description="Show the permissions for this asset. Requires admin rights of the asset.",
    )
    def show_permission(
        identifier: str,
        session: Session = Depends(get_session),  # noqa: B008
        current_user: KeycloakUser = Depends(get_user_or_raise),  # noqa: B008
    ):
        _, resource = get_asset_by_identifier(identifier, session)
        if not user_can_administer(current_user, resource.aiod_entry):
            raise HTTPException(
                status_code=HTTPStatus.FORBIDDEN,
                detail=f"You are not allowed to see permissions for asset {identifier}.",
            )

        permissions = select(Permission).where(
            Permission.aiod_entry_identifier == resource.aiod_entry.identifier
        )
        users = []
        for permission in session.scalars(permissions).all():
            if (user := get_user_by_sub(permission.user_identifier)) is not None:
                users.append({"name": user.name, "permission": permission.type_})
            else:
                logger.warning(f"Could not find user for sub {permission.user_identifier}.")
        return users

    @router.get(
        "/assets/{identifier}",
        tags=["Assets"],
        description="Fetch any asset by its identifier.",
    )
    def asset(
        identifier: str,
        get_image: bool = Query(False, description=GET_IMAGE_DESCRIPTION),
        session: Session = Depends(get_session),  # noqa: B008
        user: KeycloakUser = Depends(get_user_or_none),  # noqa: B008
    ):
        """
        Get the resource identified by AIoD identifier, return in aiod schema.
        """
        model_class, resource = get_asset_by_identifier(identifier, session)

        if not resource or resource.date_deleted is not None:
            raise HTTPException(
                status_code=HTTPStatus.NOT_FOUND,
                detail=f"No active asset found for identifier '{identifier}'",
            )

        raise_if_cannot_read(resource.aiod_entry, user)

        for router in versioned_routers.get(version, []):
            if router.resource_class == model_class:
                resource_read = router.orm_to_read(resource)
                hide_unpublished_links(session, [resource_read], user)
                if not get_image:
                    remove_image_bytes([resource_read])
                return resource_read

        raise HTTPException(
            status_code=HTTPStatus.INTERNAL_SERVER_ERROR,
            detail=f"No router found to deserialize asset of type '{model_class.__name__}'",
        )

    return router
