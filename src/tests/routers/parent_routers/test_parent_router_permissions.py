from http import HTTPStatus

import pytest
from starlette.testclient import TestClient

from database.model.concept.aiod_entry import EntryStatus
from tests.testutils.users import ALICE, BOB, logged_in_user, register_asset


@pytest.mark.parametrize(
    "path,fixture",
    [
        ("ai_resources", "publication"),
        ("ai_assets", "dataset"),
        ("agents", "organisation"),
        ("agents", "person"),
    ],
)
@pytest.mark.parametrize("status", [EntryStatus.DRAFT, EntryStatus.SUBMITTED])
def test_unpublished_asset_requires_read_permission(
    client: TestClient,
    request: pytest.FixtureRequest,
    path: str,
    fixture: str,
    status: EntryStatus,
):
    identifier = register_asset(request.getfixturevalue(fixture), owner=ALICE, status=status)

    response = client.get(f"/{path}/{identifier}")
    assert response.status_code == HTTPStatus.UNAUTHORIZED, response.json()

    with logged_in_user(BOB):
        response = client.get(f"/{path}/{identifier}", headers={"Authorization": "fake token"})
    assert response.status_code == HTTPStatus.FORBIDDEN, response.json()

    with logged_in_user(ALICE):
        response = client.get(f"/{path}/{identifier}", headers={"Authorization": "fake token"})
    assert response.status_code == HTTPStatus.OK, response.json()
    assert response.json()["identifier"] == identifier
