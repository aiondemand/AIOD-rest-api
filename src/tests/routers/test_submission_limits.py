"""
Tests for the size of a submission (at most `max_assets_per_submission` assets, no duplicates,
not empty) and for the rate limit on the deprecated v2 submit endpoint.
"""

from http import HTTPStatus

import pytest
from starlette.testclient import TestClient

from database.model.concept.aiod_entry import EntryStatus
from database.model.dataset.dataset import Dataset
from database.review import MAX_ASSETS_PER_SUBMISSION
from database.session import DbSession
from dependencies.rate_limiter import MAX_SUBMISSIONS, _submission_timestamps
from tests.testutils.users import logged_in_user
from versioning import Version

HEADERS = {"Authorization": "Fake token"}


@pytest.fixture(autouse=True)
def _clear_rate_limit_state():
    _submission_timestamps.clear()
    yield
    _submission_timestamps.clear()


def _create_drafts(client: TestClient, count: int) -> list[str]:
    with logged_in_user():
        identifiers = []
        for i in range(count):
            response = client.post("/datasets", json={"name": f"dataset {i}"}, headers=HEADERS)
            assert response.status_code == HTTPStatus.OK, response.json()
            identifiers.append(response.json()["identifier"])
    return identifiers


def _submit(client: TestClient, identifiers: list[str]):
    with logged_in_user():
        return client.post("/submissions", json={"asset_identifiers": identifiers}, headers=HEADERS)


def _validation_error(response) -> dict:
    assert response.status_code == HTTPStatus.UNPROCESSABLE_ENTITY, response.json()
    (error,) = response.json()["detail"]
    assert error["loc"] == ["body", "asset_identifiers"]
    return error


def _statuses(identifiers: list[str]) -> set[EntryStatus]:
    with DbSession() as session:
        return {session.get(Dataset, i).aiod_entry.status for i in identifiers}


def test_submission_with_the_maximum_number_of_assets(client: TestClient):
    identifiers = _create_drafts(client, MAX_ASSETS_PER_SUBMISSION)
    response = _submit(client, identifiers)
    assert response.status_code == HTTPStatus.OK, response.json()
    assert _statuses(identifiers) == {EntryStatus.SUBMITTED}


def test_submission_with_too_many_assets(client: TestClient):
    identifiers = _create_drafts(client, MAX_ASSETS_PER_SUBMISSION + 1)
    error = _validation_error(_submit(client, identifiers))
    assert error["type"] == "value_error.list.max_items"
    assert error["ctx"] == {"limit_value": MAX_ASSETS_PER_SUBMISSION}
    assert _statuses(identifiers) == {EntryStatus.DRAFT}, "nothing is submitted"


def test_empty_submission(client: TestClient):
    assert _validation_error(_submit(client, []))["type"] == "value_error.list.min_items"


def test_submission_with_duplicates(client: TestClient):
    (identifier,) = _create_drafts(client, 1)
    error = _validation_error(_submit(client, [identifier, identifier]))
    assert error["type"] == "value_error.list.unique_items"
    assert _statuses([identifier]) == {EntryStatus.DRAFT}


def test_submission_limits_are_documented(client: TestClient):
    schemas = client.get("/openapi.json").json()["components"]["schemas"]
    asset_identifiers = schemas["SubmissionCreate"]["properties"]["asset_identifiers"]
    assert asset_identifiers["minItems"] == 1
    assert asset_identifiers["maxItems"] == MAX_ASSETS_PER_SUBMISSION
    assert asset_identifiers["uniqueItems"] is True


@pytest.mark.versions(Version.V2)
def test_deprecated_submit_endpoint_is_rate_limited(client: TestClient):
    identifiers = _create_drafts(client, MAX_SUBMISSIONS + 1)
    with logged_in_user():
        for identifier in identifiers[:MAX_SUBMISSIONS]:
            response = client.post(f"/datasets/submit/{identifier}", headers=HEADERS)
            assert response.status_code == HTTPStatus.OK, response.json()

        response = client.post(f"/datasets/submit/{identifiers[-1]}", headers=HEADERS)
    assert response.status_code == HTTPStatus.TOO_MANY_REQUESTS, response.json()
    assert _statuses(identifiers[-1:]) == {EntryStatus.DRAFT}
