from http import HTTPStatus

import pytest
from starlette.testclient import TestClient

from authentication import ADMIN_ROLE
from database.authorization import PermissionType, set_permission
from database.model.concept.aiod_entry import EntryStatus
from database.model.helper_functions import get_asset_by_identifier
from tests.testutils.users import logged_in_user, kc_user_with_roles, ALICE, BOB
from database.model.bookmark.bookmark import Bookmark
from database.session import DbSession
from tests.testutils.users import register_asset, register_user
from datetime import datetime, UTC
from database.model.agent.person import Person
from database.model.agent.contact import Contact
from versioning import Version


def test_create_bookmark(
    client: TestClient,
    person: Person) -> None:

    identifier = register_asset(person)

    with logged_in_user(ALICE):
        response = client.post(
            f"/bookmarks?resource_identifier={identifier}",
            headers={"Authorization": "fake token"},
        )
    assert response.status_code == HTTPStatus.OK
    bookmark = response.json()
    assert bookmark["resource_identifier"] == identifier
    now = datetime.now(UTC)
    created_at = datetime.fromisoformat(bookmark["created_at"])
    if created_at.tzinfo is None:
        created_at = created_at.replace(tzinfo=UTC)
    assert abs((now - created_at).total_seconds()) < 5


def test_create_bookmark_for_non_existing_resource(client: TestClient) -> None:
    # Create bookmark for non existing resource.

    with logged_in_user():
        response = client.post(
            f"/bookmarks?resource_identifier=wrong_indetifier",
            headers={"Authorization": "fake token"},
        )

    assert response.status_code == HTTPStatus.NOT_FOUND
    assert response.json()["detail"] == f"Resource wrong_indetifier does not exist."


def _delete_asset(identifier: str, client: TestClient) -> None:
    with logged_in_user(kc_user_with_roles(ADMIN_ROLE)):
        response = client.delete(
            f"/persons/{identifier}", headers={"Authorization": "fake token"}
        )
    assert response.status_code == HTTPStatus.OK


def _bookmarked_identifiers(client: TestClient) -> list[str]:
    response = client.get("/bookmarks", headers={"Authorization": "fake token"})
    assert response.status_code == HTTPStatus.OK
    return [bookmark["resource_identifier"] for bookmark in response.json()]


def test_create_bookmark_for_deleted_asset(client: TestClient, person: Person) -> None:
    identifier = register_asset(person, owner=ALICE)
    _delete_asset(identifier, client)

    with logged_in_user(ALICE):
        response = client.post(
            f"/bookmarks?resource_identifier={identifier}",
            headers={"Authorization": "fake token"},
        )
        assert response.status_code == HTTPStatus.NOT_FOUND
        assert response.json()["detail"] == f"Resource {identifier} does not exist."
        assert _bookmarked_identifiers(client) == []


def test_bookmark_can_be_removed_after_asset_is_deleted(
    client: TestClient, person: Person
) -> None:
    identifier = register_asset(person)
    with logged_in_user(ALICE):
        response = client.post(
            f"/bookmarks?resource_identifier={identifier}",
            headers={"Authorization": "fake token"},
        )
        assert response.status_code == HTTPStatus.OK
    _delete_asset(identifier, client)

    with logged_in_user(ALICE):
        response = client.delete(
            f"/bookmarks?resource_identifier={identifier}",
            headers={"Authorization": "fake token"},
        )
        assert response.status_code == HTTPStatus.OK
        assert _bookmarked_identifiers(client) == []


@pytest.mark.parametrize("status", [EntryStatus.DRAFT, EntryStatus.SUBMITTED])
def test_create_bookmark_for_unpublished_asset_of_other_user(
    client: TestClient, person: Person, status: EntryStatus
) -> None:
    identifier = register_asset(person, owner=BOB, status=status)

    with logged_in_user(ALICE):
        response = client.post(
            f"/bookmarks?resource_identifier={identifier}",
            headers={"Authorization": "fake token"},
        )
        assert response.status_code == HTTPStatus.FORBIDDEN
        assert response.json()["detail"] == "You are not allowed to view this resource."
        assert _bookmarked_identifiers(client) == []


def test_create_bookmark_for_own_draft(client: TestClient, person: Person) -> None:
    identifier = register_asset(person, owner=ALICE, status=EntryStatus.DRAFT)

    with logged_in_user(ALICE):
        response = client.post(
            f"/bookmarks?resource_identifier={identifier}",
            headers={"Authorization": "fake token"},
        )
        assert response.status_code == HTTPStatus.OK
        assert _bookmarked_identifiers(client) == [identifier]


def test_create_bookmark_for_shared_draft(client: TestClient, person: Person) -> None:
    identifier = register_asset(person, owner=BOB, status=EntryStatus.DRAFT)
    with DbSession() as session:
        register_user(ALICE, session)
        _, asset = get_asset_by_identifier(identifier, session)
        set_permission(ALICE, asset.aiod_entry, session, type_=PermissionType.READ)
        session.commit()

    with logged_in_user(ALICE):
        response = client.post(
            f"/bookmarks?resource_identifier={identifier}",
            headers={"Authorization": "fake token"},
        )
        assert response.status_code == HTTPStatus.OK
        assert _bookmarked_identifiers(client) == [identifier]


def test_create_duplicate(
    client: TestClient,
    person: Person
) -> None:

    with DbSession() as session:
        identifier = register_asset(person)
        user = register_user(ALICE, session)
        now = datetime.now(UTC)
        bookmark = Bookmark(
            user_identifier=user.subject_identifier,
            resource_identifier=identifier,
            created_at=now
        )
        session.add(bookmark)
        session.commit()

    # Attempt to create a duplicate bookmark
    with logged_in_user(ALICE):
        response = client.post(
            f"/bookmarks?resource_identifier={identifier}",
            headers={"Authorization": "fake token"},
        )

    assert response.status_code == HTTPStatus.OK
    bookmark = response.json()
    assert bookmark["resource_identifier"] == identifier
    created_at = datetime.fromisoformat(bookmark["created_at"])
    if created_at.tzinfo is None:
        now = now.replace(tzinfo=None)
    assert created_at == now


def test_get_bookmarks(client: TestClient, person: Person, contact: Contact) -> None:
    with DbSession() as session:
        prsn_id = register_asset(person)
        contact_id = register_asset(contact)
        user = register_user(ALICE, session)
        session.commit()

    # Add a bookmark
    with logged_in_user(ALICE):
        response = client.post(
            f"/bookmarks?resource_identifier={prsn_id}",
            headers={"Authorization": "fake token"},
        )
        assert response.status_code == HTTPStatus.OK

        response = client.post(
            f"/bookmarks?resource_identifier={contact_id}",
            headers={"Authorization": "fake token"},
        )
        assert response.status_code == HTTPStatus.OK

        # Fetch bookmarks
        response = client.get(
            "/bookmarks",
            headers={"Authorization": "fake token"},
        )

        assert response.status_code == HTTPStatus.OK
        bookmarks = response.json()
        assert len(bookmarks) == 2


def test_delete_bookmark(
    client: TestClient,
    person: Person
) -> None:


    with DbSession() as session:
        identifier = register_asset(person)
        register_user(ALICE, session)
        session.commit()

    with logged_in_user(ALICE):
        response = client.post(
            f"/bookmarks?resource_identifier={identifier}",
            headers={"Authorization": "fake token"},
        )
    assert response.status_code == HTTPStatus.OK


    with logged_in_user(ALICE):
        response = client.delete(
            f"/bookmarks?resource_identifier={identifier}",
            headers={"Authorization": "fake token"},
            )
    assert response.status_code == HTTPStatus.OK
    assert response.json() == None

    # Confirm it's deleted
    with logged_in_user(ALICE):
        response = client.get(
            "/bookmarks",
            headers={"Authorization": "fake token"},
        )
    assert response.status_code == HTTPStatus.OK
    assert all(b["resource_identifier"] != identifier for b in response.json())


@pytest.mark.versions(Version.V2, Version.LATEST)
def test_get_bookmark_pagination(client: TestClient, publication_factory) -> None:
    PAGINATION_DEFAULT_LIMIT = 10
    publications = [publication_factory() for _ in range(PAGINATION_DEFAULT_LIMIT + 1)]
    with logged_in_user(ALICE):
        for pub in publications:
            register_asset(pub, owner=ALICE)
            response = client.post(
                f"/bookmarks?resource_identifier={pub.identifier}",
                headers={"Authorization": "fake token"},
            )
            assert response.status_code == HTTPStatus.OK

        response = client.get(
            "/bookmarks",
            headers={"Authorization": "fake token"},
        )
        assert response.status_code == HTTPStatus.OK
        assert len(response.json()) == PAGINATION_DEFAULT_LIMIT

        response = client.get(
            "/bookmarks?limit=100",
            headers={"Authorization": "fake token"},
        )
        assert response.status_code == HTTPStatus.OK
        assert len(response.json()) == PAGINATION_DEFAULT_LIMIT + 1

        response = client.get(
            "/bookmarks?offset=10",
            headers={"Authorization": "fake token"},
        )
        assert response.status_code == HTTPStatus.OK
        assert len(response.json()) == 1

        response = client.get(
            "/bookmarks?offset=8&limit=2",
            headers={"Authorization": "fake token"},
        )
        assert response.status_code == HTTPStatus.OK
        assert len(response.json()) == 2
