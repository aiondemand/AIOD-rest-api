"""
Tests for the maximum number of links an asset can receive from other assets: none of its
`has_part`, `is_part_of`, `relevant_resource` and `relevant_to` can grow beyond `max_items`,
whoever adds the links. The limit is lowered to 3 here, instead of creating 1000 assets.
"""

import copy
from http import HTTPStatus

import pytest
from sqlmodel import select
from starlette.testclient import TestClient

from authentication import ADMIN_ROLE, KeycloakUser
from database.model import resource_read_and_create
from database.model.dataset.dataset import Dataset
from database.model.news.news import News
from database.session import DbSession
from tests.testutils.users import (
    ALICE,
    BOB,
    kc_connector_with_roles,
    logged_in_user,
    register_asset,
)

HEADERS = {"Authorization": "Fake token"}
LIMIT = 3
FIELDS = [
    ("is_part_of", "has_part"),
    ("has_part", "is_part_of"),
    ("relevant_resource", "relevant_to"),
    ("relevant_to", "relevant_resource"),
]


@pytest.fixture(autouse=True)
def limit_of_3(monkeypatch: pytest.MonkeyPatch):
    limits = {"max_items_per_field": {field: LIMIT for field, _ in FIELDS}}
    monkeypatch.setattr(resource_read_and_create, "LIMITS_CONFIG", limits)


@pytest.fixture
def target(dataset: Dataset) -> str:
    """Bob's published dataset, which others link to."""
    return register_asset(dataset, owner=BOB)


def _post_news(client: TestClient, body: dict, user: KeycloakUser = ALICE):
    with logged_in_user(user):
        return client.post("/news", json={"name": "news", **body}, headers=HEADERS)


def _number_of_news() -> int:
    with DbSession() as session:
        return len(session.scalars(select(News)).all())


def _full(target: str, reverse_field: str) -> str:
    return (
        f"Cannot link to {target}: it already has the maximum of {LIMIT} links in {reverse_field}."
    )


@pytest.mark.parametrize("field,reverse_field", FIELDS)
def test_links_to_an_asset_are_limited(
    client: TestClient, target: str, field: str, reverse_field: str
):
    for _ in range(LIMIT):
        response = _post_news(client, {field: [target]})
        assert response.status_code == HTTPStatus.OK, response.json()

    response = _post_news(client, {field: [target]})
    assert response.status_code == HTTPStatus.CONFLICT, response.json()
    assert response.json()["detail"] == _full(target, reverse_field)
    assert _number_of_news() == LIMIT, "nothing is stored"


def test_request_with_one_full_target_is_rejected_entirely(
    client: TestClient, target: str, publication_factory
):
    other = register_asset(publication_factory(), owner=BOB)
    for _ in range(LIMIT):
        assert _post_news(client, {"is_part_of": [target]}).status_code == HTTPStatus.OK

    response = _post_news(client, {"is_part_of": [other, target]})
    assert response.status_code == HTTPStatus.CONFLICT, response.json()
    assert response.json()["detail"] == _full(target, "has_part")
    with logged_in_user(BOB):
        publication = client.get(f"/publications/{other}", headers=HEADERS).json()
    assert publication["has_part"] == [], "the link to the other asset is not stored either"


def test_put_can_keep_and_remove_links_to_a_full_asset(client: TestClient, target: str):
    news = [_post_news(client, {"is_part_of": [target]}).json()["identifier"] for _ in range(LIMIT)]

    with logged_in_user(ALICE):
        body = {"name": "renamed", "is_part_of": [target]}
        response = client.put(f"/news/{news[0]}", json=body, headers=HEADERS)
        assert response.status_code == HTTPStatus.OK, "keeping an existing link is allowed"

        response = client.put(
            f"/news/{news[0]}", json={"name": "renamed", "is_part_of": []}, headers=HEADERS
        )
        assert response.status_code == HTTPStatus.OK, response.json()

    response = _post_news(client, {"is_part_of": [target]})
    assert response.status_code == HTTPStatus.OK, "removing a link frees a place"


def test_admins_and_connectors_are_limited_too(client: TestClient, target: str, body_asset: dict):
    for _ in range(LIMIT):
        assert _post_news(client, {"is_part_of": [target]}).status_code == HTTPStatus.OK

    admin = KeycloakUser("Admin", {ADMIN_ROLE}, "admin000-0000-0000-0000-000000000000")
    response = _post_news(client, {"is_part_of": [target]}, user=admin)
    assert response.status_code == HTTPStatus.CONFLICT, response.json()

    body = copy.deepcopy(body_asset)
    body.update(platform="example", platform_resource_identifier="1", is_part_of=[target])
    with logged_in_user(kc_connector_with_roles()):
        response = client.post("/datasets", json=body, headers=HEADERS)
    assert response.status_code == HTTPStatus.CONFLICT, response.json()
