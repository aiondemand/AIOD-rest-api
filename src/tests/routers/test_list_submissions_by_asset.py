"""
GET /submissions?asset_identifier=<id> lists only the submissions that hold that asset,
so that a client can find the submission to retract before it changes or deletes the asset.
"""

from http import HTTPStatus

import pytest
from httpx import Response
from starlette.testclient import TestClient

from authentication import ADMIN_ROLE
from database.authorization import PermissionType, register_user, set_permission
from database.model.concept.aiod_entry import EntryStatus
from database.model.helper_functions import get_asset_by_identifier
from database.session import DbSession
from dependencies.rate_limiter import _submission_timestamps
from tests.testutils.users import (
    ALICE,
    BOB,
    REVIEWER,
    kc_user_with_roles,
    logged_in_user,
    register_asset,
)

HEADERS = {"Authorization": "Fake token"}


@pytest.fixture(autouse=True)
def _clear_rate_limit_state():
    """These tests submit; the submission rate limit keeps its state across tests."""
    _submission_timestamps.clear()
    yield
    _submission_timestamps.clear()


def _submit(client: TestClient, identifier: str) -> int:
    with logged_in_user(ALICE):
        response = client.post(
            "/submissions", json={"asset_identifiers": [identifier]}, headers=HEADERS
        )
    assert response.status_code == HTTPStatus.OK, response.json()  # noqa: S101
    return response.json()["submission_identifier"]


def _retract(client: TestClient, submission: int) -> None:
    with logged_in_user(ALICE):
        response = client.post(f"/submissions/retract/{submission}", headers=HEADERS)
    assert response.status_code == HTTPStatus.OK, response.json()  # noqa: S101


def _share(identifier: str, user, permission: PermissionType) -> None:
    with DbSession() as session:
        register_user(user, session)
        _, asset = get_asset_by_identifier(identifier, session)
        set_permission(user, asset.aiod_entry, session, type_=permission)
        session.commit()


def _list(client: TestClient, user, **params) -> Response:
    with logged_in_user(user):
        return client.get("/submissions", params=params, headers=HEADERS)


def _identifiers(response: Response) -> list[int]:
    assert response.status_code == HTTPStatus.OK, response.json()  # noqa: S101
    return [submission["identifier"] for submission in response.json()]


def test_filter_gives_the_pending_submission_of_the_asset(client: TestClient, publication_factory):
    asset = register_asset(publication_factory(), owner=ALICE, status=EntryStatus.DRAFT)
    other = register_asset(publication_factory(), owner=ALICE, status=EntryStatus.DRAFT)
    _submit(client, other)
    retracted = _submit(client, asset)
    _retract(client, retracted)
    pending = _submit(client, asset)

    response = _list(client, ALICE, mode="pending", asset_identifier=asset)

    assert _identifiers(response) == [pending]  # noqa: S101


def test_filter_with_mode_all_gives_every_submission_of_the_asset(
    client: TestClient, publication_factory
):
    asset = register_asset(publication_factory(), owner=ALICE, status=EntryStatus.DRAFT)
    other = register_asset(publication_factory(), owner=ALICE, status=EntryStatus.DRAFT)
    _submit(client, other)
    retracted = _submit(client, asset)
    _retract(client, retracted)
    pending = _submit(client, asset)

    response = _list(client, ALICE, mode="all", asset_identifier=asset)

    assert sorted(_identifiers(response)) == sorted([retracted, pending])  # noqa: S101


def test_filter_with_the_default_mode(client: TestClient, publication_factory):
    asset = register_asset(publication_factory(), owner=ALICE, status=EntryStatus.DRAFT)
    other = register_asset(publication_factory(), owner=ALICE, status=EntryStatus.DRAFT)
    pending = _submit(client, asset)
    _submit(client, other)  # the newest pending submission, but it does not hold the asset

    response = _list(client, ALICE, asset_identifier=asset)

    assert _identifiers(response) == [pending]  # noqa: S101


def test_filter_gives_nothing_for_an_asset_without_pending_submission(
    client: TestClient, publication_factory
):
    asset = register_asset(publication_factory(), owner=ALICE, status=EntryStatus.DRAFT)
    _retract(client, _submit(client, asset))

    response = _list(client, ALICE, mode="pending", asset_identifier=asset)

    assert _identifiers(response) == []  # noqa: S101


def test_reviewer_can_filter_the_submissions_of_any_user(client: TestClient, publication_factory):
    asset = register_asset(publication_factory(), owner=ALICE, status=EntryStatus.DRAFT)
    pending = _submit(client, asset)

    response = _list(client, REVIEWER, mode="pending", asset_identifier=asset)

    assert _identifiers(response) == [pending]  # noqa: S101


def test_filter_does_not_show_the_submissions_of_another_user(
    client: TestClient, publication_factory
):
    asset = register_asset(publication_factory(), owner=ALICE, status=EntryStatus.DRAFT)
    _submit(client, asset)

    response = _list(client, BOB, mode="pending", asset_identifier=asset)

    assert _identifiers(response) == []  # noqa: S101


@pytest.mark.parametrize("mode", ["pending", "newest", "oldest", "all"])
def test_administrator_of_the_asset_finds_the_submission_of_another_user(
    client: TestClient, publication_factory, mode: str
):
    asset = register_asset(publication_factory(), owner=ALICE, status=EntryStatus.DRAFT)
    other = register_asset(publication_factory(), owner=ALICE, status=EntryStatus.DRAFT)
    _share(asset, BOB, PermissionType.ADMIN)
    pending = _submit(client, asset)
    _submit(client, other)  # Bob has no permission on this asset

    found = _identifiers(_list(client, BOB, mode=mode, asset_identifier=asset))
    assert found == [pending]  # noqa: S101
    assert _identifiers(_list(client, BOB, mode=mode, asset_identifier=other)) == []  # noqa: S101
    assert _identifiers(_list(client, BOB, mode=mode)) == []  # noqa: S101

    with logged_in_user(BOB):
        response = client.post(f"/submissions/retract/{pending}", headers=HEADERS)
    assert response.status_code == HTTPStatus.OK, response.json()  # noqa: S101


def test_platform_administrator_finds_the_submission_of_another_user(
    client: TestClient, publication_factory
):
    asset = register_asset(publication_factory(), owner=ALICE, status=EntryStatus.DRAFT)
    pending = _submit(client, asset)

    response = _list(client, kc_user_with_roles(ADMIN_ROLE), mode="pending", asset_identifier=asset)

    assert _identifiers(response) == [pending]  # noqa: S101


@pytest.mark.parametrize("permission", [PermissionType.READ, PermissionType.WRITE])
def test_other_permissions_do_not_show_the_submission_of_another_user(
    client: TestClient, publication_factory, permission: PermissionType
):
    asset = register_asset(publication_factory(), owner=ALICE, status=EntryStatus.DRAFT)
    _share(asset, BOB, permission)
    _submit(client, asset)

    response = _list(client, BOB, mode="pending", asset_identifier=asset)

    assert _identifiers(response) == []  # noqa: S101


def test_filter_gives_nothing_for_an_unknown_asset(client: TestClient):
    response = _list(client, ALICE, mode="pending", asset_identifier="unknown")

    assert _identifiers(response) == []  # noqa: S101


def test_without_filter_the_list_does_not_change(client: TestClient, publication_factory):
    first = register_asset(publication_factory(), owner=ALICE, status=EntryStatus.DRAFT)
    second = register_asset(publication_factory(), owner=ALICE, status=EntryStatus.DRAFT)
    submissions = [_submit(client, first), _submit(client, second)]

    response = _list(client, ALICE, mode="pending")

    assert sorted(_identifiers(response)) == sorted(submissions)  # noqa: S101
