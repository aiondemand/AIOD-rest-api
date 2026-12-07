"""
Tests for the maximum number of items in the array fields of a POST or PUT body
(`[limits]` in the configuration). Assets stored with more items can still be read.
"""

from http import HTTPStatus

import pytest
from starlette.testclient import TestClient

from database.model.ai_resource.keyword import Keyword
from database.model.concept.aiod_entry import EntryStatus
from database.model.dataset.dataset import Dataset
from database.model import resource_read_and_create
from tests.testutils.users import logged_in_user, register_asset

HEADERS = {"Authorization": "Fake token"}


def _max_items_error(response) -> dict:
    """The validation error about too many items, from a 422 response."""
    assert response.status_code == HTTPStatus.UNPROCESSABLE_ENTITY, response.json()
    errors = [e for e in response.json()["detail"] if e["type"] == "value_error.list.max_items"]
    assert len(errors) == 1, response.json()
    return errors[0]


@pytest.mark.parametrize("count,accepted", [(100, True), (101, False)])
def test_default_limit_on_post(client: TestClient, count: int, accepted: bool):
    body = {"name": "dataset", "keyword": [f"keyword {i}" for i in range(count)]}
    with logged_in_user():
        response = client.post("/datasets", json=body, headers=HEADERS)
    if accepted:
        assert response.status_code == HTTPStatus.OK, response.json()
    else:
        error = _max_items_error(response)
        assert error["loc"] == ["body", "keyword"]
        assert error["ctx"] == {"limit_value": 100}


@pytest.mark.parametrize("field", ["has_part", "is_part_of", "relevant_resource", "relevant_to"])
def test_raised_limit_for_links(client: TestClient, field: str):
    """The limit is checked before the identifiers are looked up, so they need not exist."""
    body = {"name": "news", field: [f"data_{i:024d}" for i in range(1001)]}
    with logged_in_user():
        response = client.post("/news", json=body, headers=HEADERS)
    error = _max_items_error(response)
    assert error["loc"] == ["body", field]
    assert error["ctx"] == {"limit_value": 1000}


def test_raised_limit_for_distribution(client: TestClient):
    distributions = [{"content_url": f"https://www.example.com/{i}"} for i in range(1001)]
    with logged_in_user():
        response = client.post(
            "/datasets", json={"name": "dataset", "distribution": distributions}, headers=HEADERS
        )
    error = _max_items_error(response)
    assert error["loc"] == ["body", "distribution"]
    assert error["ctx"] == {"limit_value": 1000}


def test_limit_on_put_and_other_types(client: TestClient):
    with logged_in_user():
        response = client.post("/news", json={"name": "news"}, headers=HEADERS)
        assert response.status_code == HTTPStatus.OK, response.json()
        identifier = response.json()["identifier"]

        body = {"name": "news", "alternate_name": [f"alias {i}" for i in range(101)]}
        response = client.put(f"/news/{identifier}", json=body, headers=HEADERS)
        assert _max_items_error(response)["loc"] == ["body", "alternate_name"]

        body = {"name": "person", "expertise": [f"skill {i}" for i in range(101)]}
        response = client.post("/persons", json=body, headers=HEADERS)
        assert _max_items_error(response)["loc"] == ["body", "expertise"]


def test_asset_stored_with_more_items_can_be_read(client: TestClient, dataset: Dataset):
    dataset.keyword = [Keyword(name=f"keyword {i}") for i in range(101)]
    identifier = register_asset(dataset, status=EntryStatus.DRAFT)

    with logged_in_user():
        response = client.get(f"/datasets/{identifier}", headers=HEADERS)
        assert response.status_code == HTTPStatus.OK, response.json()
        stored = response.json()
        assert len(stored["keyword"]) == 101

        body = {
            key: value for key, value in stored.items() if key not in ("identifier", "aiod_entry")
        }
        response = client.put(f"/datasets/{identifier}", json=body, headers=HEADERS)
        assert _max_items_error(response)["loc"] == ["body", "keyword"], (
            "a PUT must stay within the limit, even if the stored asset is not"
        )


def test_limits_are_documented_in_the_request_schema_only(client: TestClient):
    schemas = client.get("/openapi.json").json()["components"]["schemas"]
    create = next(s for name, s in schemas.items() if name.startswith("DatasetCreate"))
    read = next(s for name, s in schemas.items() if name.startswith("DatasetRead"))

    assert create["properties"]["keyword"]["maxItems"] == 100
    assert create["properties"]["has_part"]["maxItems"] == 1000
    assert create["properties"]["distribution"]["maxItems"] == 1000
    assert "maxItems" not in read["properties"]["keyword"]


def test_configured_limits(monkeypatch: pytest.MonkeyPatch):
    limits = {"max_items": 7, "max_items_per_field": {"keyword": 3}}
    monkeypatch.setattr(resource_read_and_create, "LIMITS_CONFIG", limits)
    assert resource_read_and_create.max_items("keyword") == 3
    assert resource_read_and_create.max_items("alternate_name") == 7

    monkeypatch.setattr(resource_read_and_create, "LIMITS_CONFIG", {})
    assert (
        resource_read_and_create.max_items("keyword") == resource_read_and_create.DEFAULT_MAX_ITEMS
    )
