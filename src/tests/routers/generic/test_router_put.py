from http import HTTPStatus
from unittest.mock import Mock

import pytest
from sqlalchemy.engine import Engine
from starlette.testclient import TestClient

from authentication import KeycloakUser
from tests.testutils.users import logged_in_user, kc_connector_with_roles, kc_user_with_roles


@pytest.mark.parametrize(
    "title",
    ["\"'é:?", "!@#$%^&*()`~", "Ω≈ç√∫˜µ≤≥÷", "田中さんにあげて下さい", " أي بعد, ", "𝑻𝒉𝒆 𝐪𝐮𝐢𝐜𝐤", "گچپژ"],
)
def test_unicode(
    client_test_resource: TestClient,
    engine_test_resource_filled: Engine,
    title: str,
):
    with logged_in_user(kc_user_with_roles("update_test_resources")):
        response = client_test_resource.put(
            f"/test_resources/{engine_test_resource_filled}",
            json={"title": title, "platform": "openml", "platform_resource_identifier": "2"},
            headers={"Authorization": "Fake token"},
        )
    assert response.status_code == 200, response.json()
    response = client_test_resource.get(f"/test_resources/{engine_test_resource_filled}")
    assert response.status_code == 200, response.json()
    response_json = response.json()
    assert response_json["title"] == title
    assert response_json["platform"] == "openml"
    assert response_json["platform_resource_identifier"] == "2"


def test_non_existent(
    client_test_resource: TestClient,
    engine_test_resource_filled: Engine,
    mocked_privileged_token: Mock,
):
    response = client_test_resource.put(
        "/test_resources/test_2",
        json={"title": "new_title", "platform": "other", "platform_resource_identifier": "2"},
        headers={"Authorization": "Fake token"},
    )
    assert response.status_code == 404, response.json()
    response_json = response.json()
    assert response_json["detail"] == "Test_resource 'test_2' not found in the database."


def test_wrong_identifier_type(
        client_test_resource: TestClient,
        engine_test_resource_filled: Engine,
        mocked_privileged_token: Mock,
):
    response = client_test_resource.put(
        "/test_resources/data_2",
        json={"title": "new_title", "platform": "other", "platform_resource_identifier": "2"},
        headers={"Authorization": "Fake token"},
    )
    assert response.status_code == HTTPStatus.UNPROCESSABLE_ENTITY, response.json()
    response_json = response.json()
    assert "is not a valid" in response_json["detail"]


def test_too_long_name(
    client_test_resource: TestClient,
    engine_test_resource_filled: Engine,
    mocked_privileged_token: Mock,
):
    name = "a" * 251
    response = client_test_resource.put(
        f"/test_resources/{engine_test_resource_filled}", json={"title": name}, headers={"Authorization": "Fake token"}
    )
    assert response.status_code == 422, response.json()
    response_json = response.json()
    assert response_json["detail"] == [
        {
            "ctx": {"limit_value": 250},
            "loc": ["body", "title"],
            "msg": "ensure this value has at most 250 characters",
            "type": "value_error.any_str.max_length",
        }
    ]


def test_no_platform_with_platform_resource_identifier(
    client_test_resource: TestClient,
    engine_test_resource_filled: Engine,
):
    """
    The error handling should be the same as with the POST endpoints, so we're not testing all
    the possible UNIQUE / CHECK constraints here, just this one.
    """
    with logged_in_user(kc_user_with_roles("update_test_resources")):
        response = client_test_resource.put(
            f"/test_resources/{engine_test_resource_filled}",
            json={"title": "title", "platform": "other", "platform_resource_identifier": None},
            headers={"Authorization": "Fake token"},
        )
    assert response.status_code == 400, response.json()
    assert (
        response.json()["detail"]
        == "If platform is NULL, platform_resource_identifier should also be "
        "NULL, and vice versa."
    )


HEADERS = {"Authorization": "Fake token"}
FORBIDDEN_MESSAGE = "No permission to set platform or platform resource identifier."


def _post(client: TestClient, user: KeycloakUser, body: dict) -> str:
    with logged_in_user(user):
        response = client.post("/test_resources", json=body, headers=HEADERS)
    assert response.status_code == HTTPStatus.OK, response.json()
    return response.json()["identifier"]


def _put(client: TestClient, user: KeycloakUser, identifier: str, body: dict):
    with logged_in_user(user):
        return client.put(f"/test_resources/{identifier}", json=body, headers=HEADERS)


def _get_platform_fields(client: TestClient, user: KeycloakUser, identifier: str) -> tuple:
    with logged_in_user(user):
        response = client.get(f"/test_resources/{identifier}", headers=HEADERS)
    assert response.status_code == HTTPStatus.OK, response.json()
    resource = response.json()
    return resource.get("platform"), resource.get("platform_resource_identifier")


def test_put_keeps_platform_fields_if_not_provided(client_test_resource: TestClient):
    user = kc_user_with_roles()
    identifier = _post(client_test_resource, user, {"title": "title"})

    response = _put(client_test_resource, user, identifier, {"title": "new title"})

    assert response.status_code == HTTPStatus.OK, response.json()
    platform_fields = _get_platform_fields(client_test_resource, user, identifier)
    assert platform_fields == ("aiod", identifier)


def test_put_accepts_unchanged_platform_fields(client_test_resource: TestClient):
    user = kc_user_with_roles()
    identifier = _post(client_test_resource, user, {"title": "title"})
    body = {"title": "new title", "platform": "aiod", "platform_resource_identifier": identifier}

    response = _put(client_test_resource, user, identifier, body)

    assert response.status_code == HTTPStatus.OK, response.json()
    platform_fields = _get_platform_fields(client_test_resource, user, identifier)
    assert platform_fields == ("aiod", identifier)


@pytest.mark.parametrize(
    "platform_fields",
    [
        {"platform": "example", "platform_resource_identifier": "1234"},
        {"platform": "aiod", "platform_resource_identifier": "1234"},
        {"platform": "example", "platform_resource_identifier": None},
    ],
)
def test_put_platform_fields_rejected(client_test_resource: TestClient, platform_fields: dict):
    user = kc_user_with_roles()
    identifier = _post(client_test_resource, user, {"title": "title"})

    response = _put(client_test_resource, user, identifier, {"title": "title"} | platform_fields)

    assert response.status_code == HTTPStatus.FORBIDDEN, response.json()
    assert response.json()["detail"] == FORBIDDEN_MESSAGE
    platform_fields = _get_platform_fields(client_test_resource, user, identifier)
    assert platform_fields == ("aiod", identifier)


def test_put_by_editor_keeps_platform_fields_of_connector(
    client_test_resource: TestClient, engine_test_resource_filled: Engine
):
    editor = kc_user_with_roles("update_test_resources")
    identifier = engine_test_resource_filled

    response = _put(client_test_resource, editor, identifier, {"title": "new title"})

    assert response.status_code == HTTPStatus.OK, response.json()
    platform_fields = _get_platform_fields(client_test_resource, editor, identifier)
    assert platform_fields == ("example", "1")


def test_connector_can_change_platform_resource_identifier(client_test_resource: TestClient):
    connector = kc_connector_with_roles()
    body = {"title": "title", "platform": "example", "platform_resource_identifier": "1234"}
    identifier = _post(client_test_resource, connector, body)

    response = _put(
        client_test_resource, connector, identifier, body | {"platform_resource_identifier": "5678"}
    )

    assert response.status_code == HTTPStatus.OK, response.json()
    platform_fields = _get_platform_fields(client_test_resource, connector, identifier)
    assert platform_fields == ("example", "5678")


def test_connector_cannot_move_asset_to_other_platform(client_test_resource: TestClient):
    connector = kc_connector_with_roles()
    body = {"title": "title", "platform": "example", "platform_resource_identifier": "1234"}
    identifier = _post(client_test_resource, connector, body)

    response = _put(client_test_resource, connector, identifier, body | {"platform": "aiod"})

    assert response.status_code == HTTPStatus.FORBIDDEN, response.json()
    assert response.json()["detail"] == FORBIDDEN_MESSAGE
    platform_fields = _get_platform_fields(client_test_resource, connector, identifier)
    assert platform_fields == ("example", "1234")
