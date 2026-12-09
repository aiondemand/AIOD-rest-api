import copy
from unittest.mock import Mock

from starlette.testclient import TestClient
from database.model.ai_resource.resource_table import AIResourceORM
from database.session import DbSession
from tests.testutils.users import register_asset, ALICE, logged_in_user


def test_resource_bundle_api(
    client: TestClient,
    mocked_privileged_token: Mock,
    publication_factory,
    body_asset: dict,
    auto_publish: None,
):
    """
    Test creating and retrieving a ResourceBundle through the API.
    """
    resource_1 = register_asset(publication_factory(), owner=ALICE)
    resource_2 = register_asset(publication_factory(), owner=ALICE)

    # Prepare request body
    body = copy.copy(body_asset)
    body["name"] = "My AI Bundle"
    body["includes_resource"] = [resource_1, resource_2]
    body["includes_external_reference"] = ["https://example.com/resource"]


    response = client.post("/resource_bundles", json=body, headers={"Authorization": "Fake token"})
    assert response.status_code == 200, response.json()
    identifier = response.json()['identifier']

    response = client.get(f"/resource_bundles/{identifier}")
    assert response.status_code == 200, response.json()

    response_json = response.json()
    assert response_json["name"] == "My AI Bundle"
    assert set(response_json["includes_resource"]) == {resource_1, resource_2}
    assert response_json["includes_external_reference"] == ["https://example.com/resource"]


def test_external_reference_keeps_case_and_length(client: TestClient):
    """URLs may be case sensitive and longer than the 256 characters of other named values."""
    references = [
        "https://www.youtube.com/watch?v=dQw4w9WgXcQ",
        "https://www.youtube.com/watch?v=dqw4w9wgxcq",
        "https://example.com/" + "A" * 300,
    ]
    with logged_in_user():
        response = client.post(
            "/resource_bundles",
            json={"name": "bundle", "includes_external_reference": references},
            headers={"Authorization": "Fake token"},
        )
        assert response.status_code == 200, response.json()
        identifier = response.json()["identifier"]
        response = client.get(
            f"/resource_bundles/{identifier}", headers={"Authorization": "Fake token"}
        )
    assert sorted(response.json()["includes_external_reference"]) == sorted(references)
