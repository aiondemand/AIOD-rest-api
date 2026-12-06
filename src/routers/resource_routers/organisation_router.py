from database.model.agent.organisation import Organisation, organisation_versions
from dependencies.sorting import SortingParams
from routers.resource_router import ResourceRouter, raise_if_not_editable
from fastapi import UploadFile, File, HTTPException, Query, status, APIRouter, Depends
from http import HTTPStatus
from sqlmodel import select, Session
from database.session import get_session
from authentication import KeycloakUser, get_user_or_none, get_user_or_raise
from dependencies.filtering import ResourceFiltersParams
from dependencies.pagination import PaginationParams
from database.authorization import (
    user_can_administer,
    user_can_read,
    user_can_write,
)
from database.model.concept.aiod_entry import EntryStatus
from config import LIMITS_CONFIG
import datetime
from error_handling import as_http_exception
from versioning import Version

ALLOWED_IMAGE_TYPES = {"image/jpeg", "image/png", "image/gif", "image/webp", "image/bmp"}
MAX_FILE_SIZE_BYTES = 1 * 1024 * 1024  # 1MB
MAX_IMAGES_PER_ASSET: int = LIMITS_CONFIG.get("max_images_per_asset", 10)


class OrganisationRouter(ResourceRouter):
    @property
    def version(self) -> int:
        return 1

    @property
    def resource_name(self) -> str:
        return "organisation"

    @property
    def resource_name_plural(self) -> str:
        return "organisations"

    @property
    def resource_class(self) -> type[Organisation]:
        return Organisation

    # Redefined to add the `get_image` path parameter
    def get_resources_func(self):
        def get_resources(
            pagination: PaginationParams,
            sorting: SortingParams,
            resource_filters: ResourceFiltersParams,
            schema: self._possible_schemas_type = "aiod",  # type:ignore
            get_image: bool = Query(False, description="Include image bytes in response?"),
            user: KeycloakUser | None = Depends(get_user_or_none),  # noqa: B008
        ):
            return self.get_resources(
                schema=schema,
                pagination=pagination,
                sorting=sorting,
                resource_filters=resource_filters,
                user=user,
                get_image=get_image,
            )

        return get_resources

    # Redefined to add the `get_image` path parameter
    def get_resource_func(self):
        def get_resource(
            identifier: str,
            schema: self._possible_schemas_type = "aiod",  # type: ignore
            get_image: bool = Query(False, description="Include image bytes in response?"),
            user: KeycloakUser | None = Depends(get_user_or_none),  # noqa: B008
        ):
            resource = self.get_resource(
                identifier=identifier, schema=schema, user=user, platform=None, get_image=get_image
            )

            return resource

        return get_resource

    def create(self, url_prefix: str, version: Version = Version.LATEST) -> APIRouter:
        router = super().create(url_prefix)

        path = f"/{self.resource_name_plural}/{{identifier}}/image"
        add_custom_routes(self, router, path)

        return router


def add_custom_routes(router_type: ResourceRouter, router: APIRouter, path: str):  # noqa: C901
    """ "
    Add image endpoints to a resource.

    Currently supports POST, PUT, GET, DELETE (image blob, ex. logo).
    Images of an asset under submission or of a published asset cannot be added, replaced or
    deleted, except by the accounts that `raise_if_not_editable` allows.
    """

    def _get_resource(session: Session, identifier: str) -> Organisation:
        resource = session.exec(
            select(router_type.resource_class).where(
                router_type.resource_class.identifier == identifier
            )
        ).one_or_none()
        if not resource:
            raise HTTPException(
                status_code=HTTPStatus.NOT_FOUND,
                detail=f"{router_type.resource_name.capitalize()} {identifier} not found in the database.",  # noqa: E501
            )
        return resource

    def _check_user_can_edit(user: KeycloakUser, resource):
        if not (
            user_can_write(user, resource.aiod_entry)
            or user.has_role(f"update_{router_type.resource_name_plural}")
        ):
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail=f"You do not have permission to edit {router_type.resource_name_plural}.",
            )
        raise_if_not_editable(resource, user, router_type.resource_name_plural)

    @router.post(path, tags=[router_type.resource_name_plural])
    async def post_image(
        identifier: str,
        file: UploadFile = File(...),  # noqa: B008
        name: str = Query(..., description="Uploaded image filename", example="logo"),
        session=Depends(get_session),  # noqa: B008
        user: KeycloakUser = Depends(get_user_or_raise),  # noqa: B008
    ):
        validate_image_type(file)

        try:
            resource = _get_resource(session, identifier)

            _check_user_can_edit(user, resource)

            # Donot allow image upload with same name.
            # We do not check for identical image content (only name).

            if any(media.name == name for media in resource.media):
                raise HTTPException(
                    status_code=HTTPStatus.CONFLICT,
                    detail=f"An image with the name '{name}' already exists for this {router_type.resource_name}.",  # noqa: E501
                )
            if sum(1 for media in resource.media if media.binary_blob) >= MAX_IMAGES_PER_ASSET:
                raise HTTPException(
                    status_code=HTTPStatus.CONFLICT,
                    detail=f"A {router_type.resource_name} can have at most {MAX_IMAGES_PER_ASSET} "
                    "images. Delete one before adding another.",
                )

            blob = await read_image_file(file)

            media_cls = resource.__class__.media.property.mapper.class_  #  type: ignore[attr-defined]

            media = media_cls(binary_blob=blob, name=name, encoding_format=file.content_type)
            resource.media.append(media)

            try:
                session.add(media)
                session.add(resource)
                session.commit()
            except Exception as e:
                router_type._raise_clean_http_exception(e, session, resource)
            return {"identifier": resource.identifier}

        except Exception as e:
            raise router_type._raise_clean_http_exception(e, session, resource)  # noqa: B904

    @router.put(path, tags=[router_type.resource_name_plural])  # type: ignore[no-redef]
    async def replace_image(
        identifier: str,
        file: UploadFile = File(...),  # noqa: B008
        name: str = Query(...),
        session=Depends(get_session),  # noqa: B008
        user: KeycloakUser = Depends(get_user_or_raise),  # noqa: B008
    ):
        validate_image_type(file)

        try:
            resource = _get_resource(session, identifier)

            _check_user_can_edit(user, resource)

            existing_media = next((m for m in resource.media if m.name == name), None)

            if not existing_media:
                raise HTTPException(
                    status_code=HTTPStatus.NOT_FOUND,
                    detail=f"No image with the name '{name}' found in the database.",
                )

            blob = await read_image_file(file)

            existing_media.binary_blob = blob
            existing_media.encoding_format = file.content_type
            try:
                if hasattr(resource, "aiod_entry"):
                    resource.aiod_entry.date_modified = datetime.datetime.now(datetime.UTC)
                    session.merge(resource.aiod_entry)

                session.merge(existing_media)
                session.commit()
            except Exception as e:
                router_type._raise_clean_http_exception(e, session, resource)
            return None

        except Exception as e:
            raise router_type._raise_clean_http_exception(e, session, resource)  # noqa: B904

    @router.get(path, tags=[router_type.resource_name_plural])  # type: ignore[no-redef]
    async def get_images(
        identifier: str,
        session=Depends(get_session),  # noqa: B008
        user: KeycloakUser | None = Depends(get_user_or_none),  # noqa: B008
    ):
        org = _get_resource(session, identifier)
        # The same check as for GET /{resource_name_plural}/{identifier}
        if org.aiod_entry.status != EntryStatus.PUBLISHED:
            if user is None:
                raise HTTPException(
                    status_code=HTTPStatus.UNAUTHORIZED,
                    detail="This asset is not published. It requires authentication to access.",
                )
            if not user_can_read(user, org.aiod_entry):
                raise HTTPException(
                    status_code=HTTPStatus.FORBIDDEN,
                    detail="You are not allowed to view this resource.",
                )
        return [media for media in org.media if media.binary_blob]

    @router.delete(  # type: ignore[no-redef]
        path, tags=[router_type.resource_name_plural]
    )
    async def delete_image(
        identifier: str,
        name: str = Query(..., description="Name of the image to delete"),
        session=Depends(get_session),  # noqa: B008
        user: KeycloakUser = Depends(get_user_or_raise),  # noqa: B008
    ):
        try:
            resource = _get_resource(session, identifier)

            if not (
                user_can_administer(user, resource.aiod_entry)
                or user.has_role(f"delete_{router_type.resource_name_plural}")
            ):
                raise HTTPException(
                    status_code=status.HTTP_403_FORBIDDEN,
                    detail=f"You do not have permission to delete {router_type.resource_name_plural}.",  # noqa: E501
                )
            raise_if_not_editable(resource, user, router_type.resource_name_plural)

            existing_media = next((m for m in resource.media if m.name == name), None)
            if not existing_media:
                raise HTTPException(
                    status_code=HTTPStatus.NOT_FOUND,
                    detail=f"No image with the name '{name}' found for this {router_type.resource_name}.",  # noqa: E501
                )

            resource.media.remove(existing_media)
            session.delete(existing_media)
            session.add(resource)
            session.commit()
            return None
        except Exception as e:
            raise as_http_exception(e)  # noqa: B904


def validate_image_type(file: UploadFile):
    if file.content_type not in ALLOWED_IMAGE_TYPES:
        raise HTTPException(
            status_code=HTTPStatus.UNSUPPORTED_MEDIA_TYPE,
            detail=f"Unsupported file type {file.content_type}. Allowed image types: {ALLOWED_IMAGE_TYPES}.",  # noqa: E501
        )


async def read_image_file(file: UploadFile) -> bytes:
    # Read one byte more than allowed: enough to know the file is too large, without reading it all
    blob = await file.read(MAX_FILE_SIZE_BYTES + 1)
    if len(blob) > MAX_FILE_SIZE_BYTES:
        raise HTTPException(
            status_code=HTTPStatus.REQUEST_ENTITY_TOO_LARGE,
            detail="File too large (max 1MB).",
        )
    return blob


organisation_routers = {
    version: OrganisationRouter(versioned_resource)
    for version, versioned_resource in organisation_versions.items()
}
