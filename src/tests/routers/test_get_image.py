"""
GET /assets/{identifier} and search with get_all=true return image bytes only on request,
like the routes of each asset type.
"""

import io
from http import HTTPStatus

import pytest
from starlette.testclient import TestClient

from database.model.agent.organisation import Organisation
from database.model.concept.aiod_entry import EntryStatus
from tests.routers.search_routers.test_search_routers import mock_elasticsearch
from tests.testutils.users import ALICE, logged_in_user, register_asset

HEADERS = {"Authorization": "Fake token"}


@pytest.fixture
def organisation_with_logo(client: TestClient, organisation: Organisation) -> str:
    identifier = register_asset(organisation, owner=ALICE, status=EntryStatus.DRAFT)
    logo = io.BytesIO(b"\x89PNG\r\n\x1a\n...")  # fake PNG bytes
    with logged_in_user(ALICE):
        upload = client.post(
            f"/organisations/{identifier}/image",
            params={"name": "logo"},
            files={"file": ("logo.png", logo, "image/png")},
            headers=HEADERS,
        )
    assert upload.status_code == HTTPStatus.OK, upload.json()  # noqa: S101
    return identifier


def _logo(resource: dict) -> dict:
    [logo] = [media for media in resource["media"] if media["name"] == "logo"]
    return logo


def _logo_from_assets(client: TestClient, identifier: str, **params) -> dict:
    with logged_in_user(ALICE):
        response = client.get(f"/assets/{identifier}", params=params, headers=HEADERS)
    assert response.status_code == HTTPStatus.OK, response.json()  # noqa: S101
    return _logo(response.json())


def _logo_from_search(client: TestClient, identifier: str, **params) -> dict:
    mock_elasticsearch(filename_mock="organisation_search.json", identifier=identifier)
    params = {"search_query": "description", "get_all": True, **params}
    response = client.get("/search/organisations", params=params)
    assert response.status_code == HTTPStatus.OK, response.json()  # noqa: S101
    [resource] = response.json()["resources"]
    return _logo(resource)


@pytest.mark.parametrize("get_logo", [_logo_from_assets, _logo_from_search])
def test_image_bytes_are_left_out_by_default(client: TestClient, organisation_with_logo, get_logo):
    logo = get_logo(client, organisation_with_logo)

    assert not logo.get("binary_blob"), "Image bytes should be returned only on request."  # noqa: S101
    assert logo["encoding_format"] == "image/png"  # noqa: S101


@pytest.mark.parametrize("get_logo", [_logo_from_assets, _logo_from_search])
def test_image_bytes_are_returned_on_request(client: TestClient, organisation_with_logo, get_logo):
    logo = get_logo(client, organisation_with_logo, get_image=True)

    assert logo["binary_blob"], "get_image=true should return the image bytes."  # noqa: S101


@pytest.mark.parametrize("get_logo", [_logo_from_assets, _logo_from_search])
def test_leaving_image_bytes_out_keeps_them_stored(
    client: TestClient, organisation_with_logo, get_logo
):
    get_logo(client, organisation_with_logo)
    logo = get_logo(client, organisation_with_logo, get_image=True)

    assert logo["binary_blob"], "Omitting the bytes must not remove them from the database."  # noqa: S101
