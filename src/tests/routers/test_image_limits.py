"""
Tests for the image endpoints of organisations and projects: the maximum number of images per
asset (`[limits] max_images_per_asset`), and who may download the images.
"""

import io
from http import HTTPStatus

import pytest
from starlette.testclient import TestClient

from database.model.concept.aiod_entry import EntryStatus
from routers.resource_routers.organisation_router import MAX_IMAGES_PER_ASSET
from tests.testutils.users import BOB, logged_in_user, register_asset

HEADERS = {"Authorization": "Fake token"}


@pytest.fixture(params=["organisation", "project"])
def resource_pair(request):
    return request.param, request.getfixturevalue(request.param)


def _image():
    return {"file": ("image.png", io.BytesIO(b"\x89PNG\r\n\x1a\n..."), "image/png")}


def _add_image(client: TestClient, name: str, identifier: str, image_name: str):
    return client.post(
        f"/{name}s/{identifier}/image",
        params={"name": image_name},
        files=_image(),
        headers=HEADERS,
    )


def _image_names(client: TestClient, name: str, identifier: str) -> list[str]:
    response = client.get(f"/{name}s/{identifier}/image", headers=HEADERS)
    assert response.status_code == HTTPStatus.OK, response.json()
    return [image["name"] for image in response.json()]


def _store_images(resource, count: int) -> None:
    """Give `resource` `count` images directly in the database, bypassing the endpoint."""
    media_class = type(resource).media.property.mapper.class_
    resource.media = [
        media_class(name=f"stored {i}", binary_blob=b"\x89PNG", encoding_format="image/png")
        for i in range(count)
    ]


def test_maximum_number_of_images(client: TestClient, resource_pair):
    name, resource = resource_pair
    resource.media = []
    identifier = register_asset(resource, status=EntryStatus.DRAFT)

    with logged_in_user():
        for i in range(MAX_IMAGES_PER_ASSET):
            response = _add_image(client, name, identifier, f"image {i}")
            assert response.status_code == HTTPStatus.OK, response.json()

        response = _add_image(client, name, identifier, "one too many")
        assert response.status_code == HTTPStatus.CONFLICT, response.json()
        assert response.json()["detail"] == (
            f"A {name} can have at most {MAX_IMAGES_PER_ASSET} images. "
            "Delete one before adding another."
        )
        assert len(_image_names(client, name, identifier)) == MAX_IMAGES_PER_ASSET

        response = client.put(
            f"/{name}s/{identifier}/image",
            params={"name": "image 0"},
            files=_image(),
            headers=HEADERS,
        )
        assert response.status_code == HTTPStatus.OK, "replacing does not add an image"

        response = client.delete(
            f"/{name}s/{identifier}/image", params={"name": "image 0"}, headers=HEADERS
        )
        assert response.status_code == HTTPStatus.OK, response.json()
        response = _add_image(client, name, identifier, "after a delete")
        assert response.status_code == HTTPStatus.OK, response.json()


def test_asset_stored_with_more_images(client: TestClient, resource_pair):
    name, resource = resource_pair
    _store_images(resource, MAX_IMAGES_PER_ASSET + 1)
    identifier = register_asset(resource, status=EntryStatus.DRAFT)

    with logged_in_user():
        assert len(_image_names(client, name, identifier)) == MAX_IMAGES_PER_ASSET + 1
        response = _add_image(client, name, identifier, "one more")
        assert response.status_code == HTTPStatus.CONFLICT, response.json()

        response = client.put(
            f"/{name}s/{identifier}/image",
            params={"name": "stored 0"},
            files=_image(),
            headers=HEADERS,
        )
        assert response.status_code == HTTPStatus.OK, response.json()


@pytest.mark.parametrize("status", [EntryStatus.DRAFT, EntryStatus.SUBMITTED])
def test_images_of_unpublished_asset_are_not_public(
    client: TestClient, resource_pair, status: EntryStatus
):
    name, resource = resource_pair
    _store_images(resource, 1)
    identifier = register_asset(resource, owner=BOB, status=status)

    response = client.get(f"/{name}s/{identifier}/image")
    assert response.status_code == HTTPStatus.UNAUTHORIZED, response.json()

    with logged_in_user():  # another user
        response = client.get(f"/{name}s/{identifier}/image", headers=HEADERS)
    assert response.status_code == HTTPStatus.FORBIDDEN, response.json()

    with logged_in_user(BOB):
        assert _image_names(client, name, identifier) == ["stored 0"], "the owner can see them"


def test_images_of_published_asset_are_public(client: TestClient, resource_pair):
    name, resource = resource_pair
    _store_images(resource, 1)
    identifier = register_asset(resource, owner=BOB)

    response = client.get(f"/{name}s/{identifier}/image")
    assert response.status_code == HTTPStatus.OK, response.json()
    assert [image["name"] for image in response.json()] == ["stored 0"]
