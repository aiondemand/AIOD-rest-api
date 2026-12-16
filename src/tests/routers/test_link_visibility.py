"""
Tests for links that are shown on both assets (`has_part`/`is_part_of` and
`relevant_resource`/`relevant_to`). A link is only shown when the other asset is published, or
when the viewer may see that asset anyway. A PUT does not remove links its sender cannot see.
An asset cannot link to itself.
"""

from http import HTTPStatus

import pytest
from starlette.testclient import TestClient

from authentication import ADMIN_ROLE, KeycloakUser
from database.model.ai_resource.resource_table import AIResourcePartLink
from database.model.concept.aiod_entry import EntryStatus
from database.model.dataset.dataset import Dataset
from database.session import DbSession
from routers.link_visibility import LINK_FIELDS
from tests.testutils.users import (
    ALICE,
    BOB,
    REVIEWER,
    bypass_reviewer_publish_everything,
    logged_in_user,
    register_asset,
)

HEADERS = {"Authorization": "Fake token"}
ADMIN = KeycloakUser("Admin", {ADMIN_ROLE}, "admin000-0000-0000-0000-000000000000")
CURATOR = KeycloakUser("Curator", {"update_datasets"}, "curator0-0000-0000-0000-000000000000")


def _get(client: TestClient, path: str, user: KeycloakUser | None = None) -> dict:
    if user is None:
        response = client.get(path)
    else:
        with logged_in_user(user):
            response = client.get(path, headers=HEADERS)
    assert response.status_code == HTTPStatus.OK, response.json()
    return response.json()


def _post_news(client: TestClient, user: KeycloakUser, body: dict) -> str:
    with logged_in_user(user):
        response = client.post("/news", json={"name": "news", **body}, headers=HEADERS)
    assert response.status_code == HTTPStatus.OK, response.json()
    return response.json()["identifier"]


@pytest.fixture
def bobs_published_dataset(dataset: Dataset) -> str:
    return register_asset(dataset, owner=BOB)


@pytest.mark.parametrize(
    "field,shown_as",
    [
        ("is_part_of", "has_part"),
        ("has_part", "is_part_of"),
        ("relevant_resource", "relevant_to"),
        ("relevant_to", "relevant_resource"),
    ],
)
def test_link_from_draft_is_hidden_on_published_asset(
    client: TestClient, bobs_published_dataset: str, field: str, shown_as: str
):
    dataset = bobs_published_dataset
    news = _post_news(client, ALICE, {field: [dataset]})

    assert _get(client, f"/datasets/{dataset}")[shown_as] == [], "hidden from anyone"
    assert _get(client, f"/datasets/{dataset}", BOB)[shown_as] == [], "hidden from its owner"
    assert _get(client, f"/datasets/{dataset}", ALICE)[shown_as] == [news], (
        "shown to the news owner"
    )
    assert _get(client, f"/datasets/{dataset}", ADMIN)[shown_as] == [news], "shown to admins"
    assert _get(client, f"/news/{news}", ALICE)[field] == [dataset], "the dataset is published"


def test_link_is_shown_once_the_draft_is_accepted(client: TestClient, bobs_published_dataset: str):
    dataset = bobs_published_dataset
    news = _post_news(client, ALICE, {"is_part_of": [dataset]})
    with logged_in_user(ALICE):
        response = client.post("/submissions", json={"asset_identifiers": [news]}, headers=HEADERS)
    assert response.status_code == HTTPStatus.OK, response.json()
    submission = response.json()["submission_identifier"]

    assert _get(client, f"/datasets/{dataset}")["has_part"] == [], "not yet reviewed"
    assert _get(client, f"/datasets/{dataset}", REVIEWER)["has_part"] == [news], (
        "reviewers see assets under submission"
    )
    submitted = _get(client, f"/submissions/{submission}", REVIEWER)["assets"][0]
    assert submitted["is_part_of"] == [dataset], "the reviewer sees the link in the submission"

    with logged_in_user(REVIEWER):
        response = client.post(
            "/reviews",
            json={"submission_identifier": submission, "decision": "accepted"},
            headers=HEADERS,
        )
    assert response.status_code == HTTPStatus.OK, response.json()
    assert _get(client, f"/datasets/{dataset}")["has_part"] == [news], "reviewed, so shown"


def test_links_are_hidden_in_other_responses(client: TestClient, bobs_published_dataset: str):
    dataset = bobs_published_dataset
    _post_news(client, ALICE, {"is_part_of": [dataset]})

    listed = [d for d in _get(client, "/datasets") if d["identifier"] == dataset]
    assert listed[0]["has_part"] == []
    assert _get(client, f"/assets/{dataset}")["has_part"] == []
    owned = _get(client, "/user/resources", BOB)["dataset"]
    assert owned[0]["has_part"] == []


def test_put_keeps_links_its_sender_cannot_see(client: TestClient, bobs_published_dataset: str):
    """A curator corrects Bob's published dataset by sending back what they see. Alice's link
    from her draft is not in that response, and must not be removed by the PUT."""
    dataset = bobs_published_dataset
    news = _post_news(client, ALICE, {"is_part_of": [dataset]})

    body = _get(client, f"/datasets/{dataset}", CURATOR)
    assert body["has_part"] == []
    body = {key: value for key, value in body.items() if key not in ("identifier", "aiod_entry")}
    body["name"] = "corrected name"
    with logged_in_user(CURATOR):
        response = client.put(f"/datasets/{dataset}", json=body, headers=HEADERS)
    assert response.status_code == HTTPStatus.OK, response.json()

    assert _get(client, f"/datasets/{dataset}", ALICE)["has_part"] == [news]
    assert _get(client, f"/news/{news}", ALICE)["is_part_of"] == [dataset]


def test_put_by_owner_of_draft_keeps_hidden_links(client: TestClient, dataset: Dataset):
    dataset_id = register_asset(dataset, owner=BOB, status=EntryStatus.DRAFT)
    news = _post_news(client, ALICE, {"is_part_of": [dataset_id]})

    with logged_in_user(BOB):
        response = client.put(
            f"/datasets/{dataset_id}", json={"name": "new name", "has_part": []}, headers=HEADERS
        )
    assert response.status_code == HTTPStatus.OK, response.json()
    # Alice cannot see Bob's draft dataset either, so check as an admin, who sees everything
    assert _get(client, f"/news/{news}", ALICE)["is_part_of"] == []
    assert _get(client, f"/news/{news}", ADMIN)["is_part_of"] == [dataset_id]


def test_owner_can_add_and_remove_links_between_own_drafts(client: TestClient):
    part = _post_news(client, ALICE, {})
    whole = _post_news(client, ALICE, {"has_part": [part]})
    assert _get(client, f"/news/{whole}", ALICE)["has_part"] == [part]
    assert _get(client, f"/news/{part}", ALICE)["is_part_of"] == [whole]

    with logged_in_user(ALICE):
        response = client.put(
            f"/news/{whole}", json={"name": "news", "has_part": []}, headers=HEADERS
        )
    assert response.status_code == HTTPStatus.OK, response.json()
    assert _get(client, f"/news/{whole}", ALICE)["has_part"] == []
    assert _get(client, f"/news/{part}", ALICE)["is_part_of"] == []


def test_links_between_published_assets_are_shown(client: TestClient, bobs_published_dataset: str):
    dataset = bobs_published_dataset
    news = _post_news(client, ALICE, {"relevant_resource": [dataset]})
    bypass_reviewer_publish_everything()
    assert _get(client, f"/datasets/{dataset}")["relevant_to"] == [news]
    assert _get(client, f"/news/{news}")["relevant_resource"] == [dataset]


@pytest.mark.parametrize(
    "fields",
    [
        ("has_part",),
        ("is_part_of",),
        ("relevant_resource",),
        ("relevant_to",),
        ("has_part", "is_part_of"),
        ("relevant_resource", "relevant_to"),
    ],
)
def test_asset_cannot_link_to_itself(client: TestClient, fields: tuple[str, ...]):
    other = _post_news(client, ALICE, {})
    news = _post_news(client, ALICE, {})

    body = {"name": "new name", **{field: [other, news] for field in fields}}
    with logged_in_user(ALICE):
        response = client.put(f"/news/{news}", json=body, headers=HEADERS)

    assert response.status_code == HTTPStatus.UNPROCESSABLE_ENTITY, response.json()
    assert response.json()["detail"] == (
        f"An asset cannot link to itself: remove {news} from {', '.join(fields)}."
    )
    stored = _get(client, f"/news/{news}", ALICE)
    assert stored["name"] == "news", "nothing is changed"
    for field in LINK_FIELDS:
        assert stored[field] == [], "the valid link is not stored either"


def test_stored_self_link_can_be_removed(client: TestClient):
    """Self-links could be stored before they were rejected."""
    news = _post_news(client, ALICE, {})
    with DbSession() as session:
        session.add(AIResourcePartLink(parent_identifier=news, child_identifier=news))
        session.commit()
    stored = _get(client, f"/news/{news}", ALICE)
    assert stored["has_part"] == stored["is_part_of"] == [news]

    with logged_in_user(ALICE):
        response = client.put(f"/news/{news}", json={"name": "news"}, headers=HEADERS)
    assert response.status_code == HTTPStatus.OK, response.json()
    stored = _get(client, f"/news/{news}", ALICE)
    assert stored["has_part"] == stored["is_part_of"] == []
