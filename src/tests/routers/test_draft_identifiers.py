"""
Tests for AIOD-396 and the related leak of draft identifiers through /stats:
- GET /ai_resources/{id}, /ai_assets/{id} and /agents/{id} apply the same read check as
  GET /{type}/{id}: a draft is only returned to the users who may see it.
- GET /stats/top/... only counts the views of published assets that are not deleted, and only
  GET requests count as views.
"""

import datetime
from http import HTTPStatus

import pytest
from sqlmodel import select
from starlette.testclient import TestClient

from authentication import ADMIN_ROLE, KeycloakUser
from database.model.access.access_log import AssetAccessLog
from database.model.concept.aiod_entry import EntryStatus
from database.model.knowledge_asset.publication import Publication
from database.session import DbSession
from tests.testutils.users import ALICE, BOB, logged_in_user, register_asset

HEADERS = {"Authorization": "Fake token"}
ADMIN = KeycloakUser("Admin", {ADMIN_ROLE}, "admin000-0000-0000-0000-000000000000")


def _get(client: TestClient, path: str, user: KeycloakUser | None = None):
    if user is None:
        return client.get(path)
    with logged_in_user(user):
        return client.get(path, headers=HEADERS)


@pytest.fixture(
    params=[("ai_resources", "dataset"), ("ai_assets", "dataset"), ("agents", "person")],
    ids=["ai_resources", "ai_assets", "agents"],
)
def parent_path_and_asset(request):
    path, fixture = request.param
    return path, request.getfixturevalue(fixture)


@pytest.mark.parametrize("status", [EntryStatus.DRAFT, EntryStatus.SUBMITTED])
def test_parent_endpoints_do_not_return_drafts_to_others(
    client: TestClient, parent_path_and_asset, status: EntryStatus
):
    path, asset = parent_path_and_asset
    identifier = register_asset(asset, owner=BOB, status=status)
    url = f"/{path}/{identifier}"

    response = _get(client, url)
    assert response.status_code == HTTPStatus.UNAUTHORIZED, response.json()
    assert _get(client, url, ALICE).status_code == HTTPStatus.FORBIDDEN

    for allowed in (BOB, ADMIN):
        response = _get(client, url, allowed)
        assert response.status_code == HTTPStatus.OK, response.json()
        assert response.json()["identifier"] == identifier


def test_parent_endpoints_return_published_assets_to_anyone(
    client: TestClient, parent_path_and_asset
):
    path, asset = parent_path_and_asset
    identifier = register_asset(asset, owner=BOB)
    response = _get(client, f"/{path}/{identifier}")
    assert response.status_code == HTTPStatus.OK, response.json()
    assert response.json()["identifier"] == identifier


def test_parent_endpoints_hide_links_from_drafts(client: TestClient, publication_factory):
    published = register_asset(publication_factory(), owner=BOB)
    with logged_in_user(ALICE):
        response = client.post(
            "/news", json={"name": "draft news", "is_part_of": [published]}, headers=HEADERS
        )
    assert response.status_code == HTTPStatus.OK, response.json()
    draft = response.json()["identifier"]

    assert _get(client, f"/ai_resources/{published}").json()["has_part"] == []
    assert _get(client, f"/ai_resources/{published}", ALICE).json()["has_part"] == [draft]


def _log_views(identifier: str, count: int, status: int = HTTPStatus.OK) -> None:
    with DbSession() as session:
        for _ in range(count):
            session.add(
                AssetAccessLog(asset_id=identifier, resource_type="publications", status=status)
            )
        session.commit()


@pytest.fixture
def viewed_publications(publication_factory) -> dict[str, str]:
    """Publications in each state, with views: the draft and the deleted one have the most."""
    identifiers = {
        "published": register_asset(publication_factory(), owner=BOB),
        "other published": register_asset(publication_factory(), owner=BOB),
        "draft": register_asset(publication_factory(), owner=BOB, status=EntryStatus.DRAFT),
        "deleted": register_asset(publication_factory(), owner=BOB),
    }
    with DbSession() as session:
        deleted = session.get(Publication, identifiers["deleted"])
        deleted.date_deleted = datetime.datetime.now(datetime.UTC)
        session.commit()
    _log_views(identifiers["published"], 5)
    _log_views(identifiers["other published"], 2)
    _log_views(identifiers["other published"], 9, status=HTTPStatus.NOT_FOUND)
    _log_views(identifiers["draft"], 10)
    _log_views(identifiers["deleted"], 8)
    return identifiers


def test_top_lists_only_published_assets(client: TestClient, viewed_publications: dict):
    response = client.get("/stats/top/publications")
    assert response.status_code == HTTPStatus.OK, response.json()
    assert response.json() == [
        {"asset_id": viewed_publications["published"], "hits": 5},
        {"asset_id": viewed_publications["other published"], "hits": 2},
    ]
    assert client.get("/stats/top/publications", params={"limit": 1}).json() == [
        {"asset_id": viewed_publications["published"], "hits": 5}
    ]
    assert client.get("/stats/top/unknown_type").json() == []


def test_top_lists_an_asset_once_it_is_published(client: TestClient, viewed_publications: dict):
    with DbSession() as session:
        draft = session.get(Publication, viewed_publications["draft"])
        draft.aiod_entry.status = EntryStatus.PUBLISHED
        session.commit()
    top = client.get("/stats/top/publications", params={"limit": 1}).json()
    assert top == [{"asset_id": viewed_publications["draft"], "hits": 10}]


def test_top_all(client: TestClient, viewed_publications: dict):
    response = client.get("/stats/top/all")
    assert response.status_code == HTTPStatus.OK, response.json()
    assert response.json() == [
        {"type": "publications", "asset": viewed_publications["published"], "hits": 5},
        {"type": "publications", "asset": viewed_publications["other published"], "hits": 2},
    ]


def _views_of(identifier: str) -> int:
    with DbSession() as session:
        query = select(AssetAccessLog).where(AssetAccessLog.asset_id == identifier)
        return len(session.scalars(query).all())


def test_only_get_requests_are_views(client: TestClient, publication_factory):
    identifier = register_asset(publication_factory(), status=EntryStatus.DRAFT)
    with logged_in_user():
        response = client.get(f"/publications/{identifier}", headers=HEADERS)
        assert response.status_code == HTTPStatus.OK, response.json()
        response = client.put(
            f"/publications/{identifier}", json={"name": "renamed"}, headers=HEADERS
        )
        assert response.status_code == HTTPStatus.OK, response.json()
        response = client.delete(f"/publications/{identifier}", headers=HEADERS)
        assert response.status_code == HTTPStatus.OK, response.json()
    assert _views_of(identifier) == 1, "only the GET is logged"
