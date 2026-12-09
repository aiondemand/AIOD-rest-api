"""A PUT replaces the whole resource, also its nested objects (such as the description or the
geo of a location): a nested object that is null or left out is removed."""

from http import HTTPStatus

import pytest
from sqlmodel import func, select
from starlette.testclient import TestClient

from database.model.agent.location import GeoORM
from database.model.ai_resource.text import TextORM
from database.session import DbSession
from tests.testutils.users import logged_in_user

HEADERS = {"Authorization": "Fake token"}


def _request(client: TestClient, method: str, path: str, body: dict | None = None) -> dict:
    with logged_in_user():
        response = client.request(method, path, json=body, headers=HEADERS)
    assert response.status_code == HTTPStatus.OK, response.json()
    return response.json()


def _count(orm_class) -> int:
    with DbSession() as session:
        return session.scalar(select(func.count()).select_from(orm_class))


@pytest.mark.parametrize("geo", [{}, {"geo": None}], ids=["left out", "null"])
def test_put_removes_geo(client: TestClient, geo: dict):
    body = {
        "name": "Alice",
        "location": [
            {
                "address": {"street": "Old street 1", "postal_code": "1111"},
                "geo": {"latitude": 52.1, "longitude": 5.1},
            }
        ],
    }
    identifier = _request(client, "POST", "/contacts", body)["identifier"]
    n_geo = _count(GeoORM)

    body = {"name": "Alice", "location": [{"address": {"street": "New street 9"}} | geo]}
    _request(client, "PUT", f"/contacts/{identifier}", body)

    contact = _request(client, "GET", f"/contacts/{identifier}")
    assert contact["location"] == [{"address": {"street": "New street 9"}}]
    assert _count(GeoORM) == n_geo - 1, "The geo should be deleted, not only unlinked"


@pytest.mark.parametrize("description", [{}, {"description": None}], ids=["left out", "null"])
def test_put_removes_description(client: TestClient, description: dict):
    body = {"name": "dataset", "description": {"plain": "Old description"}}
    identifier = _request(client, "POST", "/datasets", body)["identifier"]
    n_text = _count(TextORM)

    _request(client, "PUT", f"/datasets/{identifier}", {"name": "dataset"} | description)

    dataset = _request(client, "GET", f"/datasets/{identifier}")
    assert "description" not in dataset or dataset["description"] is None
    assert _count(TextORM) == n_text - 1, "The text should be deleted, not only unlinked"


def test_put_updates_description(client: TestClient):
    body = {"name": "dataset", "description": {"plain": "Old description"}}
    identifier = _request(client, "POST", "/datasets", body)["identifier"]

    body = {"name": "dataset", "description": {"plain": "New description"}}
    _request(client, "PUT", f"/datasets/{identifier}", body)

    dataset = _request(client, "GET", f"/datasets/{identifier}")
    assert dataset["description"] == {"plain": "New description"}


def test_put_keeps_aiod_entry(client: TestClient):
    """The aiod_entry is created by the server, so it is kept when it is left out."""
    identifier = _request(client, "POST", "/datasets", {"name": "dataset"})["identifier"]
    before = _request(client, "GET", f"/datasets/{identifier}")["aiod_entry"]

    _request(client, "PUT", f"/datasets/{identifier}", {"name": "renamed"})

    after = _request(client, "GET", f"/datasets/{identifier}")["aiod_entry"]
    assert after["date_created"] == before["date_created"]
    assert after["status"] == before["status"]
