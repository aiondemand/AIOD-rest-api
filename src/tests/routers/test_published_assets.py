"""
Tests for changes to published assets. A published asset is what the reviewer accepted: its owners
cannot change it anymore. Only platform administrators, users with the `update_<assets>` role and
the connector of the asset's own platform can.
"""

import copy
import io
from http import HTTPStatus

import pytest
from starlette.testclient import TestClient

from authentication import ADMIN_ROLE, KeycloakUser
from database.model.agent.organisation import Organisation
from database.model.concept.aiod_entry import EntryStatus
from database.model.dataset.dataset import Dataset
from database.session import DbSession
from tests.testutils.users import (
    ALICE,
    kc_connector_with_roles,
    kc_user_with_roles,
    logged_in_user,
    register_asset,
)

HEADERS = {"Authorization": "Fake token"}
PUBLISHED_DETAIL = (
    "This asset is published and can no longer be changed. Contact the AIoD platform "
    "administrators if it needs a correction."
)


def _image(name: str = "logo.png"):
    return {"file": (name, io.BytesIO(b"\x89PNG\r\n\x1a\n..."), "image/png")}


def _stored_dataset(identifier: str) -> tuple[str, EntryStatus]:
    """The name and status of the stored dataset."""
    with DbSession() as session:
        dataset = session.get(Dataset, identifier)
        return dataset.name, dataset.aiod_entry.status


def _image_names(identifier: str) -> list[str]:
    with DbSession() as session:
        return sorted(media.name for media in session.get(Organisation, identifier).media)


def test_owner_cannot_change_published_asset(
    client: TestClient, body_asset: dict, dataset: Dataset
):
    identifier = register_asset(dataset)
    original_name = dataset.name

    body = copy.deepcopy(body_asset)
    body["name"] = "new name"
    with logged_in_user():
        response = client.put(f"/datasets/{identifier}", json=body, headers=HEADERS)
    assert response.status_code == HTTPStatus.FORBIDDEN, response.json()
    assert response.json()["detail"] == PUBLISHED_DETAIL

    assert _stored_dataset(identifier) == (original_name, EntryStatus.PUBLISHED), (
        "a rejected PUT changes nothing"
    )


def test_owner_can_change_draft(client: TestClient, body_asset: dict, dataset: Dataset):
    identifier = register_asset(dataset, status=EntryStatus.DRAFT)

    body = copy.deepcopy(body_asset)
    body["name"] = "new name"
    with logged_in_user():
        response = client.put(f"/datasets/{identifier}", json=body, headers=HEADERS)
    assert response.status_code == HTTPStatus.OK, response.json()
    assert _stored_dataset(identifier) == ("new name", EntryStatus.DRAFT)


def test_owner_can_delete_published_asset(client: TestClient, dataset: Dataset):
    identifier = register_asset(dataset)
    with logged_in_user():
        response = client.delete(f"/datasets/{identifier}", headers=HEADERS)
    assert response.status_code == HTTPStatus.OK, response.json()


@pytest.mark.parametrize("role", [ADMIN_ROLE, "update_datasets"])
def test_staff_can_change_published_asset(
    client: TestClient, body_asset: dict, dataset: Dataset, role: str
):
    identifier = register_asset(dataset, owner=ALICE)

    body = copy.deepcopy(body_asset)
    body["name"] = "corrected name"
    staff = KeycloakUser("Staff", {role}, "staff000-0000-0000-0000-000000000000")
    with logged_in_user(staff):
        response = client.put(f"/datasets/{identifier}", json=body, headers=HEADERS)
    assert response.status_code == HTTPStatus.OK, response.json()

    assert _stored_dataset(identifier) == ("corrected name", EntryStatus.PUBLISHED), (
        "a staff correction stays public"
    )


def test_update_role_of_other_type_cannot_change_published_asset(
    client: TestClient, body_asset: dict, dataset: Dataset
):
    """`update_organisations` does not allow changing a published dataset."""
    user = kc_user_with_roles("update_organisations")
    identifier = register_asset(dataset, owner=user)
    with logged_in_user(user):
        response = client.put(f"/datasets/{identifier}", json=body_asset, headers=HEADERS)
    assert response.status_code == HTTPStatus.FORBIDDEN, response.json()
    assert response.json()["detail"] == PUBLISHED_DETAIL


def test_connector_can_change_published_asset_of_own_platform(client: TestClient, body_asset: dict):
    body = copy.deepcopy(body_asset)
    body["platform"] = "example"
    body["platform_resource_identifier"] = "example_id"
    with logged_in_user(kc_connector_with_roles()):
        response = client.post("/datasets", json=body, headers=HEADERS)
        assert response.status_code == HTTPStatus.OK, response.json()
        identifier = response.json()["identifier"]

        body["name"] = "synced name"
        response = client.put(f"/datasets/{identifier}", json=body, headers=HEADERS)
        assert response.status_code == HTTPStatus.OK, response.json()

    assert _stored_dataset(identifier) == ("synced name", EntryStatus.PUBLISHED)


def test_connector_cannot_change_published_asset_of_other_platform(
    client: TestClient, body_asset: dict, dataset: Dataset
):
    """Being a connector for some platform is not enough, even for an owner of the asset."""
    dataset.platform = "example"
    dataset.platform_resource_identifier = "example_id"
    other_connector = KeycloakUser(
        "Other connector", {"platform_zenodo"}, "otherconn-0000-0000-0000-000000000000"
    )
    identifier = register_asset(dataset, owner=other_connector)

    with logged_in_user(other_connector):
        response = client.put(f"/datasets/{identifier}", json=body_asset, headers=HEADERS)
    assert response.status_code == HTTPStatus.FORBIDDEN, response.json()
    assert response.json()["detail"] == PUBLISHED_DETAIL


def test_owner_cannot_add_image_to_published_asset(client: TestClient, organisation: Organisation):
    identifier = register_asset(organisation)
    images_before = _image_names(identifier)
    with logged_in_user():
        response = client.post(
            f"/organisations/{identifier}/image",
            params={"name": "logo"},
            files=_image(),
            headers=HEADERS,
        )
    assert response.status_code == HTTPStatus.FORBIDDEN, response.json()
    assert response.json()["detail"] == PUBLISHED_DETAIL
    assert _image_names(identifier) == images_before


@pytest.mark.parametrize("method", ["put", "delete"])
def test_owner_cannot_replace_or_delete_image_of_published_asset(
    client: TestClient, organisation: Organisation, method: str
):
    identifier = register_asset(organisation, status=EntryStatus.DRAFT)
    with logged_in_user():
        response = client.post(
            f"/organisations/{identifier}/image",
            params={"name": "logo"},
            files=_image(),
            headers=HEADERS,
        )
        assert response.status_code == HTTPStatus.OK, response.json()
        with DbSession() as session:
            session.get(Organisation, identifier).aiod_entry.status = EntryStatus.PUBLISHED
            session.commit()

        kwargs = {"files": _image()} if method == "put" else {}
        response = getattr(client, method)(
            f"/organisations/{identifier}/image",
            params={"name": "logo"},
            headers=HEADERS,
            **kwargs,
        )
    assert response.status_code == HTTPStatus.FORBIDDEN, response.json()
    assert response.json()["detail"] == PUBLISHED_DETAIL
    assert "logo" in _image_names(identifier)


def test_owner_cannot_delete_image_of_submitted_asset(
    client: TestClient, organisation: Organisation
):
    identifier = register_asset(organisation, status=EntryStatus.DRAFT)
    with logged_in_user():
        response = client.post(
            f"/organisations/{identifier}/image",
            params={"name": "logo"},
            files=_image(),
            headers=HEADERS,
        )
        assert response.status_code == HTTPStatus.OK, response.json()
        with DbSession() as session:
            session.get(Organisation, identifier).aiod_entry.status = EntryStatus.SUBMITTED
            session.commit()

        response = client.delete(
            f"/organisations/{identifier}/image", params={"name": "logo"}, headers=HEADERS
        )
    assert response.status_code == HTTPStatus.FORBIDDEN, response.json()
    assert response.json()["detail"] == "You cannot edit an asset under submission."
    assert "logo" in _image_names(identifier)


@pytest.mark.parametrize("role", [ADMIN_ROLE, "update_organisations"])
def test_staff_can_change_images_of_published_asset(
    client: TestClient, organisation: Organisation, role: str
):
    identifier = register_asset(organisation, owner=ALICE)
    staff = KeycloakUser("Staff", {role}, "staff000-0000-0000-0000-000000000000")
    with logged_in_user(staff):
        response = client.post(
            f"/organisations/{identifier}/image",
            params={"name": "logo"},
            files=_image(),
            headers=HEADERS,
        )
        assert response.status_code == HTTPStatus.OK, response.json()

        response = client.put(
            f"/organisations/{identifier}/image",
            params={"name": "logo"},
            files=_image(),
            headers=HEADERS,
        )
        assert response.status_code == HTTPStatus.OK, response.json()

    with DbSession() as session:
        stored = session.get(Organisation, identifier)
        assert stored.aiod_entry.status == EntryStatus.PUBLISHED
