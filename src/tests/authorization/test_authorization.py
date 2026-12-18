from datetime import datetime, timedelta, UTC
from http import HTTPStatus
from typing import Callable
from unittest.mock import Mock

import pytest
from starlette.testclient import TestClient

from authentication import KeycloakUser, ADMIN_ROLE, REVIEWER_ROLE
from database.authorization import (
    PermissionType,
    user_can_read,
    user_can_write,
    user_can_administer,
    set_permission,
    Permission,
)
from database.model.concept.aiod_entry import AIoDEntryORM, EntryStatus
from database.review import Decision, ReviewCreate, Submission
from database.session import DbSession
from database.model.knowledge_asset.publication import Publication
from routers.resource_router import lock_entry_for_submission
from routers.review_router import ListMode
from tests.testutils.users import (
    ALICE,
    BOB,
    REVIEWER,
    _register_user_in_db,
    logged_in_user,
    register_asset,
    kc_user_with_roles,
    set_to_draft,
)
from versioning import Version


def test_admin_can_delete_asset(client, publication):
    identifier = register_asset(publication, owner=ALICE, status=EntryStatus.PUBLISHED)
    with logged_in_user(kc_user_with_roles(ADMIN_ROLE)):
        response = client.delete(
            f"/publications/{identifier}", headers={"Authorization": "Fake token"}
        )
        assert response.status_code == HTTPStatus.OK, response.json()


def test_admin_can_remove_permission(client, publication):
    identifier = register_asset(publication, owner=ALICE, status=EntryStatus.PUBLISHED)
    with logged_in_user(kc_user_with_roles(ADMIN_ROLE)):
        response = client.post(
            "/assets/permissions",
            json={
                "asset_identifier": identifier,
                "user": ALICE._subject_identifier,
                "permission_type": None,
            },
            headers={"Authorization": "Fake token"},
        )
        assert response.status_code == HTTPStatus.OK, response.json()

    with DbSession() as session:
        permission = session.get(
            Permission, {"user_identifier": ALICE._subject_identifier, "aiod_entry_identifier": 1}
        )
        assert permission is None


def test_admin_can_change_permission(client, publication):
    identifier = register_asset(publication, owner=ALICE, status=EntryStatus.PUBLISHED)
    _register_user_in_db(BOB)

    with logged_in_user(kc_user_with_roles(ADMIN_ROLE)):
        response = client.post(
            "/assets/permissions",
            json={
                "asset_identifier": identifier,
                "user": BOB._subject_identifier,
                "permission_type": PermissionType.ADMIN.value,
            },
            headers={"Authorization": "Fake token"},
        )
        assert response.status_code == HTTPStatus.OK, response.json()

    with DbSession() as session:
        permission = session.get(
            Permission, {"user_identifier": BOB._subject_identifier, "aiod_entry_identifier": 1}
        )
        assert permission is not None
        assert permission.type_ == PermissionType.ADMIN


def test_user_must_be_logged_in_to_publish(client, publication):
    response = client.post("/publications", content=publication.json(), headers=None)
    assert response.status_code == HTTPStatus.UNAUTHORIZED

    with logged_in_user(ALICE):
        response = client.post(
            "/publications", content=publication.json(), headers={"Authorization": "Fake token"}
        )
        assert response.status_code == HTTPStatus.OK, response.json()


def test_new_asset_is_draft(client, publication, mocked_privileged_token: Mock):
    with logged_in_user(ALICE):
        response = client.post(
            "/publications", content=publication.json(), headers={"Authorization": "Fake token"}
        )
        assert response.status_code == HTTPStatus.OK, response.json()

        server_data = client.get(
            f"/publications/{response.json()['identifier']}",
            headers={"Authorization": "Fake token"},
        ).json()
        assert server_data["aiod_entry"]["status"] == EntryStatus.DRAFT


def test_drafts_are_private(
    client,
    publication,
    mocked_privileged_token: Mock,
):
    with logged_in_user(ALICE):
        response = client.post(
            "/publications", content=publication.json(), headers={"Authorization": "Fake token"}
        )
        assert response.status_code == HTTPStatus.OK, response.json()

    response = client.get(f"/publications/{response.json()['identifier']}")
    pytest.skip("Privacy rules not yet implemented.")
    # assert response.status_code == HTTPStatus.FORBIDDEN
    # through list
    # through ES
    # with and without authentication


@pytest.mark.versions(Version.V2)
@pytest.mark.parametrize("comment", [None, "foo"])
def test_user_can_submit_draft_for_review_v2(comment, client, publication):
    identifier = register_asset(publication, owner=ALICE, status=EntryStatus.DRAFT)
    content = f'{{"comment": "{comment}"}}' if comment else None

    with logged_in_user(ALICE):
        submission = client.post(
            f"/publications/submit/{identifier}",
            headers={"Authorization": "Fake token"},
            content=content,
        )
        assert submission.status_code == HTTPStatus.OK, submission.json()
        assert "submission_identifier" in submission.json()

    with logged_in_user(REVIEWER):
        queue = client.get("/submissions", headers={"Authorization": "Fake token"})
        assert queue.status_code == HTTPStatus.OK, queue.json()
        assert len(queue.json()) == 1, "A successful request should result in a submission."
        [sub] = queue.json()
        assert sub["requestee_identifier"] == ALICE._subject_identifier
        assert sub["comment"] == (comment if comment else ""), "Comment should be stored."


@pytest.mark.parametrize("comment", [None, "foo"])
def test_user_can_submit_draft_for_review(comment, client, publication):
    identifier = register_asset(publication, owner=ALICE, status=EntryStatus.DRAFT)
    content: dict[str, str | list[str]] = {"asset_identifiers": [identifier]}
    if comment:
        content["comment"] = comment

    with logged_in_user(ALICE):
        submission = client.post(
            "/submissions",
            headers={"Authorization": "Fake token"},
            json=content,
        )
        assert submission.status_code == HTTPStatus.OK, submission.json()
        assert "submission_identifier" in submission.json()

    with logged_in_user(REVIEWER):
        queue = client.get("/submissions", headers={"Authorization": "Fake token"})
        assert queue.status_code == HTTPStatus.OK, queue.json()
        assert len(queue.json()) == 1, "A successful request should result in a submission."
        [sub] = queue.json()
        assert sub["requestee_identifier"] == ALICE._subject_identifier
        assert sub["comment"] == (comment if comment else ""), "Comment should be stored."


def test_user_needs_to_own_all_assets_for_submission(client, publication_factory):
    own = register_asset(publication_factory(), owner=ALICE, status=EntryStatus.DRAFT)
    bobs_publication = publication_factory()
    other = register_asset(bobs_publication, owner=BOB, status=EntryStatus.DRAFT)
    content: dict[str, str | list[str]] = {"asset_identifiers": [own, other]}

    with logged_in_user(ALICE):
        submission = client.post(
            "/submissions",
            headers={"Authorization": "Fake token"},
            json=content,
        )
        reason = "Request should be rejected because Alice does not own `other`."
        assert submission.status_code == HTTPStatus.FORBIDDEN, reason
        assert "You do not have permission" in submission.json()["detail"]

    with DbSession() as session:
        session.add(bobs_publication)
        set_permission(
            user=ALICE,
            resource=bobs_publication.aiod_entry,
            session=session,
            type_=PermissionType.ADMIN,
        )
        session.commit()

    with logged_in_user(ALICE):
        submission = client.post(
            "/submissions",
            headers={"Authorization": "Fake token"},
            json=content,
        )
        reason = "Request should be accepted because Alice does now co-owns `other`."
        assert submission.status_code == HTTPStatus.OK, reason


def test_user_can_not_submit_other_for_review(client, publication):
    identifier = register_asset(publication, owner=ALICE, status=EntryStatus.DRAFT)

    with logged_in_user(BOB):
        submission = client.post(
            "/submissions",
            headers={"Authorization": "Fake token"},
            json={"asset_identifiers": [identifier]},
        )
        assert submission.status_code == HTTPStatus.FORBIDDEN, submission.json()

    with logged_in_user(REVIEWER):
        queue = client.get("/submissions", headers={"Authorization": "Fake token"})
        assert queue.status_code == HTTPStatus.OK, queue.json()
        assert len(queue.json()) == 0, "A rejected request should not result in a submission."


def test_a_draft_is_not_pending_for_review(client, publication):
    register_asset(publication, owner=ALICE, status=EntryStatus.DRAFT)

    with logged_in_user(REVIEWER):
        queue = client.get("/submissions", headers={"Authorization": "Fake token"})
        assert queue.status_code == HTTPStatus.OK, queue.json()
        assert len(queue.json()) == 0, "An asset is only pending for review after submission."


def test_a_submitted_asset_is_pending_for_review(client, publication):
    register_asset(publication, owner=ALICE, status=EntryStatus.SUBMITTED)

    with logged_in_user(REVIEWER):
        queue = client.get("/submissions", headers={"Authorization": "Fake token"})
        assert queue.status_code == HTTPStatus.OK, queue.json()
        assert len(queue.json()) == 1, "A submitted asset should be pending until a review is done."


def test_get_submission_by_id(client, publication):
    identifier = register_asset(publication, owner=ALICE, status=EntryStatus.PUBLISHED)

    with logged_in_user(REVIEWER):
        submission = client.get("/submissions/1", headers={"Authorization": "Fake token"})
        assert submission.status_code == HTTPStatus.OK, submission.json()

        submission_dict = submission.json()
        submission_date = submission_dict.pop("request_date")
        review_date = submission_dict["reviews"][0].pop("decision_date")
        assert submission_date < review_date
        reviews = submission_dict.pop("reviews")
        assets = submission_dict.pop("assets")
        assert submission_dict == {
            "identifier": 1,
            "comment": "",
            "requestee_identifier": ALICE._subject_identifier,
        }
        assert reviews == [
            {
                "identifier": 1,
                "decision": "accepted",
                "comment": "foo",
                "submission_identifier": 1,
            }
        ]
        # Verify that the asset is now returned in its Read format
        # (check for aiod_entry which is a hallmark of the Read models)
        assert len(assets) == 1
        assert "aiod_entry" in assets[0]
        assert assets[0]["identifier"] == identifier


def test_get_submission_by_id_must_be_reviewer_or_owner(client, publication):
    register_asset(publication, owner=ALICE, status=EntryStatus.SUBMITTED)
    _register_user_in_db(REVIEWER)
    _register_user_in_db(BOB)

    for allowed_user in [REVIEWER, ALICE]:
        with logged_in_user(allowed_user):
            submission = client.get("/submissions/1", headers={"Authorization": "Fake token"})
            assert submission.status_code == HTTPStatus.OK, submission.json()

    with logged_in_user(BOB):
        submission = client.get("/submissions/1", headers={"Authorization": "Fake token"})
        # Probably should be changed to Administrators of the asset instead of just submitter.
        assert submission.status_code == HTTPStatus.FORBIDDEN, (
            "Only reviewer and submitter should be able to see the review."
        )


def test_unknown_submission_raises_404(client):
    with logged_in_user(REVIEWER):
        queue = client.get("/submissions/1", headers={"Authorization": "Fake token"})
        assert queue.status_code == HTTPStatus.NOT_FOUND


@pytest.mark.parametrize(
    ("user", "mode", "assets", "reason"),
    [
        (REVIEWER, ListMode.PENDING, [2, 3], "Reviewer can see all pending reviews."),
        (REVIEWER, ListMode.COMPLETED, [1], "Reviewer can see all completed reviews."),
        (REVIEWER, ListMode.ALL, [1, 2, 3], "Reviewer can see all reviews."),
        (ALICE, ListMode.PENDING, [2], "Alice has one pending submission and can not see Bob's."),
        (ALICE, ListMode.COMPLETED, [1], "Alice only has one completed submission."),
        (ALICE, ListMode.ALL, [1, 2], "Alice can see all her reviews, but not Bob's."),
        (BOB, ListMode.PENDING, [3], "Bob has one pending submission and can not see Alice's."),
        (BOB, ListMode.COMPLETED, [], "Bob has no completed submission."),
        (BOB, ListMode.ALL, [3], "Bob can see all his reviews, but not Alice's."),
    ],
)
def test_submission_by_state_respects_privacy(
    user: KeycloakUser,
    mode: ListMode,
    assets: list[int],
    reason: str,
    client: TestClient,
    publication,
):
    register_asset(publication, owner=ALICE, status=EntryStatus.PUBLISHED)
    register_asset(publication, owner=ALICE, status=EntryStatus.SUBMITTED)
    register_asset(publication, owner=BOB, status=EntryStatus.SUBMITTED)

    with logged_in_user(user):
        queue = client.get(f"/submissions?mode={mode}", headers={"Authorization": "Fake token"})
        assert queue.status_code == HTTPStatus.OK, queue.json()
        returned_submissions = [submission["identifier"] for submission in queue.json()]
        assert returned_submissions == assets, f"{reason} Response: {queue.json()}"


def test_an_published_asset_is_not_pending_for_review(client, publication):
    register_asset(publication, owner=ALICE, status=EntryStatus.PUBLISHED)

    with logged_in_user(REVIEWER):
        queue = client.get(
            f"/submissions?mode={ListMode.PENDING}", headers={"Authorization": "Fake token"}
        )
        assert queue.status_code == HTTPStatus.OK, queue.json()
        assert len(queue.json()) == 0, (
            "After publication, the submission is no longer pending a review."
        )

        queue = client.get(
            f"/submissions?mode={ListMode.COMPLETED}", headers={"Authorization": "Fake token"}
        )
        assert queue.status_code == HTTPStatus.OK, queue.json()
        assert len(queue.json()) == 1, "After publication, the review request is completed."


@pytest.mark.parametrize(
    ("user", "mode", "asset", "reason"),
    [
        (REVIEWER, ListMode.OLDEST, 2, "Reviewer can see both Alice and Bob's submission."),
        (REVIEWER, ListMode.NEWEST, 3, "Reviewer can see both Alice and Bob's submission."),
        (ALICE, ListMode.OLDEST, 2, "Alice only has one pending submission."),
        (ALICE, ListMode.NEWEST, 2, "Alice only has one pending submission."),
        (BOB, ListMode.OLDEST, 3, "Bob only has one pending submission."),
        (BOB, ListMode.NEWEST, 3, "Bob only has one pending submission."),
    ],
)
def test_retrieving_single_submission_works(
    user: KeycloakUser,
    mode: ListMode,
    asset: int,
    reason: str,
    client: TestClient,
    publication_factory,
):
    publication = publication_factory()
    oldest = publication_factory()
    newest = publication_factory()

    register_asset(publication, owner=ALICE, status=EntryStatus.PUBLISHED)
    register_asset(oldest, owner=ALICE, status=EntryStatus.SUBMITTED)
    register_asset(newest, owner=BOB, status=EntryStatus.SUBMITTED)

    with logged_in_user(user):
        queue = client.get(f"/submissions?mode={mode}", headers={"Authorization": "Fake token"})
        assert queue.status_code == HTTPStatus.OK, queue.json()
        assert queue.json()[0]["identifier"] == asset, reason


@pytest.mark.parametrize(
    ("days", "oldest", "newest"),
    [
        ((2, 3, 1), 3, 2),  # The order of the dates differs from the order of the identifiers
        ((1, 1, 1), 1, 3),  # The identifier decides between submissions with the same date
    ],
)
def test_single_submission_is_selected_by_date(
    client: TestClient,
    publication_factory,
    days: tuple[int, ...],
    oldest: int,
    newest: int,
):
    for _ in days:
        register_asset(publication_factory(), owner=ALICE, status=EntryStatus.SUBMITTED)
    with DbSession() as session:
        for identifier, day in enumerate(days, start=1):
            session.get(Submission, identifier).request_date = datetime(2026, 1, day, tzinfo=UTC)
        session.commit()

    with logged_in_user(REVIEWER):
        for mode, expected in [(ListMode.OLDEST, oldest), (ListMode.NEWEST, newest)]:
            queue = client.get(f"/submissions?mode={mode}", headers={"Authorization": "Fake token"})
            assert queue.status_code == HTTPStatus.OK, queue.json()
            assert [submission["identifier"] for submission in queue.json()] == [expected], mode


def test_submission_lock_reads_the_committed_status(publication):
    """A concurrent submission must see the status that another submission committed.

    The lock itself is only enforced by MySQL; SQLite ignores FOR UPDATE.
    """
    identifier = register_asset(publication, owner=ALICE, status=EntryStatus.DRAFT)
    with DbSession() as session:
        entry = session.get(Publication, identifier).aiod_entry
        assert entry.status == EntryStatus.DRAFT

        with DbSession() as concurrent_session:
            concurrent_session.get(
                Publication, identifier
            ).aiod_entry.status = EntryStatus.SUBMITTED
            concurrent_session.commit()

        assert entry.status == EntryStatus.DRAFT, "The session still has the old status"
        lock_entry_for_submission(session, entry)
        assert entry.status == EntryStatus.SUBMITTED


def test_user_can_retract_assets(client, publication):
    register_asset(publication, owner=ALICE, status=EntryStatus.SUBMITTED)
    with logged_in_user(ALICE):
        response = client.post("/submissions/retract/1", headers={"Authorization": "Fake token"})
        assert "review_identifier" in response.json()
        assert Decision.RETRACTED == response.json()["decision"]

    with logged_in_user(REVIEWER):
        queue = client.get(
            f"/submissions?mode={ListMode.PENDING}", headers={"Authorization": "Fake token"}
        )
        assert queue.status_code == HTTPStatus.OK, queue.json()
        assert len(queue.json()) == 0, "A retracted request should not remain pending."


def test_other_user_can_not_retract_assets(client, publication):
    _identifier = register_asset(publication, owner=ALICE, status=EntryStatus.SUBMITTED)

    with logged_in_user(BOB):
        response = client.post("/submissions/retract/1", headers={"Authorization": "Fake token"})
        assert response.status_code == HTTPStatus.FORBIDDEN, response.json()


def test_retract_unknown_submission(client):
    with logged_in_user(ALICE):
        response = client.post(
            "/submissions/retract/999999", headers={"Authorization": "Fake token"}
        )
    assert response.status_code == HTTPStatus.NOT_FOUND, response.json()
    assert response.json()["detail"] == "Submission 999999 not found."


def test_retract_rejects_identifier_that_is_not_an_integer(client):
    with logged_in_user(ALICE):
        response = client.post("/submissions/retract/abc", headers={"Authorization": "Fake token"})
    assert response.status_code == HTTPStatus.UNPROCESSABLE_ENTITY, response.json()


def test_submission_identifier_is_an_integer_in_the_openapi_spec(client):
    paths = client.get("/openapi.json").json()["paths"]
    prefix = client.version.prefix
    retract = paths[f"{prefix}/submissions/retract/{{submission_identifier}}"]["post"]["parameters"]
    get = paths[f"{prefix}/submissions/{{identifier}}"]["get"]["parameters"]
    assert {p["name"]: p["schema"]["type"] for p in retract if p["in"] == "path"} == {
        "submission_identifier": "integer"
    }
    assert {p["name"]: p["schema"]["type"] for p in get if p["in"] == "path"} == {
        "identifier": "integer"
    }


def test_user_needs_only_one_asset_to_retract(client, publication_factory):
    own = register_asset(publication_factory(), owner=ALICE, status=EntryStatus.DRAFT)
    bobs_publication = publication_factory()
    other = register_asset(bobs_publication, owner=BOB, status=EntryStatus.DRAFT)
    with DbSession() as session:
        session.add(bobs_publication)
        set_permission(
            user=ALICE,
            resource=bobs_publication.aiod_entry,
            session=session,
            type_=PermissionType.ADMIN,
        )
        session.commit()

    content: dict[str, str | list[str]] = {"asset_identifiers": [own, other]}
    with logged_in_user(ALICE):
        submission = client.post(
            "/submissions",
            headers={"Authorization": "Fake token"},
            json=content,
        )
        assert submission.status_code == HTTPStatus.OK
    submission_identifier = submission.json()["submission_identifier"]

    with logged_in_user(BOB):
        submission = client.post(
            f"/submissions/retract/{submission_identifier}",
            headers={"Authorization": "Fake token"},
            json=content,
        )
        reason = "Since Bob owns one of the two assets, he can retract the submission."
        assert submission.status_code == HTTPStatus.OK, reason


@pytest.mark.parametrize("status", EntryStatus)
def test_user_cannot_delete_submitted_asset(status: EntryStatus, publication, client):
    identifier = register_asset(publication, owner=ALICE, status=status)

    with logged_in_user(ALICE):
        response = client.delete(
            f"/publications/{identifier}",
            headers={"Authorization": "Fake token"},
        )
        if status == EntryStatus.SUBMITTED:
            assert response.status_code == HTTPStatus.FORBIDDEN, response.json()
            assert "submission" in response.json()["detail"].lower(), (
                "Error message should mention the submission."
            )
        else:
            assert response.status_code == HTTPStatus.OK, response.json()


def test_user_can_edit_asset_in_draft(publication, client):
    identifier = register_asset(publication, owner=ALICE, status=EntryStatus.DRAFT)
    new_name = "Alice in Wonderland"

    with logged_in_user(ALICE):
        response = client.put(
            f"/publications/{identifier}",
            content=f'{{"name": "{new_name}"}}',
            headers={"Authorization": "Fake token"},
        )
        assert response.status_code == HTTPStatus.OK, response.json()
        updated_publication = client.get(
            f"/publications/{identifier}",
            headers={"Authorization": "Fake token"},
        ).json()
        assert updated_publication["name"] == new_name


def test_user_cannot_edit_asset_in_submission(publication, client):
    identifier = register_asset(publication, owner=ALICE, status=EntryStatus.SUBMITTED)
    new_name = "Alice in Wonderland"

    with logged_in_user(ALICE):
        response = client.put(
            f"/publications/{identifier}",
            content=f'{{"name": "{new_name}"}}',
            headers={"Authorization": "Fake token"},
        )
        assert response.status_code == HTTPStatus.FORBIDDEN, response.json()


def test_only_reviewer_can_approve_submission(publication, client):
    identifier = register_asset(publication, owner=ALICE, status=EntryStatus.SUBMITTED)
    _register_user_in_db(REVIEWER)

    with logged_in_user(ALICE):
        response = client.post(
            "/reviews",
            content=str(
                ReviewCreate(decision=Decision.ACCEPTED, submission_identifier=1, comment="").json()
            ),
            headers={"Authorization": "Fake token"},
        )
        assert response.status_code == HTTPStatus.FORBIDDEN, response.json()

    with logged_in_user(REVIEWER):
        response = client.post(
            "/reviews",
            content=str(
                ReviewCreate(decision=Decision.ACCEPTED, submission_identifier=1, comment="").json()
            ),
            headers={"Authorization": "Fake token"},
        )
        assert response.status_code == HTTPStatus.OK, response.json()

    response = client.get(f"/publications/{identifier}")
    assert response.status_code == HTTPStatus.OK, response.json()
    assert response.json()["aiod_entry"]["status"] == EntryStatus.PUBLISHED


def test_approval_sets_date_made_public(publication, client):
    publication.aiod_entry = AIoDEntryORM(date_modified=datetime(2020, 1, 1, tzinfo=UTC))
    identifier = register_asset(publication, owner=ALICE, status=EntryStatus.SUBMITTED)
    _register_user_in_db(REVIEWER)

    before = datetime.now(UTC)
    with logged_in_user(REVIEWER):
        response = client.post(
            "/reviews",
            content=str(
                ReviewCreate(decision=Decision.ACCEPTED, submission_identifier=1, comment="").json()
            ),
            headers={"Authorization": "Fake token"},
        )
        assert response.status_code == HTTPStatus.OK, response.json()

    response = client.get(f"/publications/{identifier}")
    assert response.status_code == HTTPStatus.OK, response.json()
    date_made_public = datetime.fromisoformat(response.json()["aiod_entry"]["date_made_public"])
    assert before < date_made_public.replace(tzinfo=UTC)

    today = before.strftime("%Y-%m-%d")
    response = client.get("/publications", params={"date_modified_after": today})
    assert response.json() == [], "The approval does not change date_modified."
    response = client.get("/publications", params={"date_made_public_after": today})
    assert [p["identifier"] for p in response.json()] == [identifier]


def test_date_changed_after_returns_modified_or_made_public(publication_factory, client):
    """A client that keeps a copy of the assets needs the assets that were modified *or* made
    public since its last sync. The two separate filters together only return those that were
    both."""
    old = datetime(2020, 1, 1, tzinfo=UTC)
    now = datetime.now(UTC)

    def published(date_modified: datetime, date_made_public: datetime | None) -> str:
        asset = publication_factory()
        asset.aiod_entry = AIoDEntryORM(
            date_modified=date_modified, date_made_public=date_made_public
        )
        return register_asset(asset, owner=ALICE, status=EntryStatus.PUBLISHED)

    corrected = published(date_modified=now, date_made_public=old)
    approved = published(date_modified=old, date_made_public=now)
    new = published(date_modified=now, date_made_public=now)
    published(date_modified=old, date_made_public=old)  # unchanged
    published(date_modified=old, date_made_public=None)  # unchanged, published without a review
    without_review = published(date_modified=now, date_made_public=None)

    def listed(**filters: str) -> set[str]:
        response = client.get("/publications", params=filters)
        assert response.status_code == HTTPStatus.OK, response.json()
        return {publication["identifier"] for publication in response.json()}

    today = now.strftime("%Y-%m-%d")
    assert listed(date_modified_after=today) == {corrected, new, without_review}
    assert listed(date_made_public_after=today) == {approved, new}
    assert listed(date_modified_after=today, date_made_public_after=today) == {new}
    assert listed(date_changed_after=today) == {corrected, approved, new, without_review}
    tomorrow = (now + timedelta(days=1)).strftime("%Y-%m-%d")
    assert listed(date_changed_after=tomorrow) == set()


def test_date_made_public_is_set_once(publication, client):
    """A second approval keeps the date of the first. The API has no way to unpublish an asset,
    so the test sets it back to draft itself."""
    # Not Alice: the other tests in this file use up her submissions (rate limit).
    owner = KeycloakUser("Carol", set(), "carol000-0000-0000-0000-000000000000")
    identifier = register_asset(publication, owner=owner, status=EntryStatus.SUBMITTED)
    _register_user_in_db(REVIEWER)
    headers = {"Authorization": "Fake token"}

    def accept(submission_identifier: int) -> str:
        with logged_in_user(REVIEWER):
            response = client.post(
                "/reviews",
                json={"submission_identifier": submission_identifier, "decision": "accepted"},
                headers=headers,
            )
            assert response.status_code == HTTPStatus.OK, response.json()
        response = client.get(f"/publications/{identifier}")
        assert response.status_code == HTTPStatus.OK, response.json()
        return response.json()["aiod_entry"]["date_made_public"]

    first = accept(1)
    assert first is not None

    set_to_draft(identifier)
    with logged_in_user(owner):
        response = client.post(
            "/submissions", json={"asset_identifiers": [identifier]}, headers=headers
        )
        assert response.status_code == HTTPStatus.OK, response.json()
    assert accept(response.json()["submission_identifier"]) == first


def test_reviewer_can_reject_submission(publication, client):
    identifier = register_asset(publication, owner=ALICE, status=EntryStatus.SUBMITTED)
    _register_user_in_db(REVIEWER)

    with logged_in_user(REVIEWER):
        response = client.post(
            "/reviews",
            content=str(
                ReviewCreate(decision=Decision.REJECTED, submission_identifier=1, comment="").json()
            ),
            headers={"Authorization": "Fake token"},
        )
        assert response.status_code == HTTPStatus.OK, response.json()

    # Because the rejected asset is back in draft status, it requires authentication to access.
    with logged_in_user(ALICE):
        response = client.get(
            f"/publications/{identifier}",
            headers={"Authorization": "Fake token"},
        )
    assert response.status_code == HTTPStatus.OK, response.json()
    assert response.json()["aiod_entry"]["status"] == EntryStatus.DRAFT


@pytest.mark.parametrize("permission", [PermissionType.WRITE, PermissionType.ADMIN])
def test_reviewer_cannot_approve_own_submission(
    permission: PermissionType, publication_factory: Callable[[], Publication], client: TestClient
):
    # Create an asset and add REVIEWER as a collaborator (write/admin)
    _register_user_in_db(REVIEWER)

    publication = publication_factory()
    register_asset(publication, owner=ALICE, status=EntryStatus.SUBMITTED)

    with DbSession() as session:
        session.add(publication)
        set_permission(REVIEWER, publication.aiod_entry, session, type_=permission)
        session.commit()

    # See if the review endpoint correctly rejects collaborators from reviewing the asset
    with logged_in_user(REVIEWER):
        response = client.post(
            "/reviews",
            content=str(
                ReviewCreate(decision=Decision.ACCEPTED, submission_identifier=1, comment="").json()
            ),
            headers={"Authorization": "Fake token"},
        )
        assert response.status_code == HTTPStatus.FORBIDDEN, response.json()


@pytest.mark.parametrize(
    "roles", [(ADMIN_ROLE,), (ADMIN_ROLE, REVIEWER_ROLE)], ids=["admin", "admin-and-reviewer"]
)
def test_admin_can_review_submission_of_another_user(
    roles: tuple[str, ...], publication: Publication, client: TestClient
):
    """The admin role gives write access to every asset, but does not make it an own asset."""
    identifier = register_asset(publication, owner=ALICE, status=EntryStatus.SUBMITTED)
    admin = kc_user_with_roles(*roles)

    with logged_in_user(admin):
        response = client.post(
            "/reviews",
            content=str(
                ReviewCreate(decision=Decision.ACCEPTED, submission_identifier=1, comment="").json()
            ),
            headers={"Authorization": "Fake token"},
        )
    assert response.status_code == HTTPStatus.OK, response.json()

    response = client.get(f"/publications/{identifier}")
    assert response.status_code == HTTPStatus.OK, response.json()
    assert response.json()["aiod_entry"]["status"] == EntryStatus.PUBLISHED


def test_admin_sees_submissions_of_other_users(publication: Publication, client: TestClient):
    """An administrator may review, so needs to see what there is to review."""
    identifier = register_asset(publication, owner=ALICE, status=EntryStatus.SUBMITTED)
    headers = {"Authorization": "Fake token"}

    with logged_in_user(kc_user_with_roles(ADMIN_ROLE)):
        submissions = client.get("/submissions?mode=pending", headers=headers)
        submission = client.get("/submissions/1", headers=headers)

    assert submissions.status_code == HTTPStatus.OK, submissions.json()
    assert [s["identifier"] for s in submissions.json()] == [1]
    assert submission.status_code == HTTPStatus.OK, submission.json()
    assert [a["identifier"] for a in submission.json()["assets"]] == [identifier]


def test_user_without_role_does_not_see_submissions_of_other_users(
    publication: Publication, client: TestClient
):
    register_asset(publication, owner=ALICE, status=EntryStatus.SUBMITTED)
    headers = {"Authorization": "Fake token"}

    with logged_in_user(BOB):
        submissions = client.get("/submissions?mode=pending", headers=headers)
        submission = client.get("/submissions/1", headers=headers)

    assert submissions.status_code == HTTPStatus.OK, submissions.json()
    assert submissions.json() == []
    assert submission.status_code == HTTPStatus.FORBIDDEN, submission.json()


@pytest.mark.parametrize("permission", [PermissionType.WRITE, PermissionType.ADMIN])
def test_admin_cannot_review_own_asset(
    permission: PermissionType, publication: Publication, client: TestClient
):
    admin = _register_user_in_db(kc_user_with_roles(ADMIN_ROLE))
    register_asset(publication, owner=ALICE, status=EntryStatus.SUBMITTED)
    with DbSession() as session:
        session.add(publication)
        set_permission(admin, publication.aiod_entry, session, type_=permission)
        session.commit()

    with logged_in_user(admin):
        response = client.post(
            "/reviews",
            content=str(
                ReviewCreate(decision=Decision.ACCEPTED, submission_identifier=1, comment="").json()
            ),
            headers={"Authorization": "Fake token"},
        )
    assert response.status_code == HTTPStatus.FORBIDDEN, response.json()
    assert "which you own or can edit" in response.json()["detail"]


def test_permission_type_order():
    permissions = {PermissionType.READ, PermissionType.WRITE, PermissionType.ADMIN}
    please_update_msg = "Test needs to be updated when PermissionTypes are added or removed."
    assert set(PermissionType) == permissions, please_update_msg

    assert PermissionType.ADMIN > PermissionType.WRITE
    assert PermissionType.ADMIN > PermissionType.READ
    assert PermissionType.WRITE > PermissionType.READ


@pytest.mark.parametrize("owner", [ALICE, BOB, REVIEWER])
def test_user_can_read(owner, publication):
    identifier = register_asset(publication, owner=owner, status=EntryStatus.PUBLISHED)
    # `user_can_*` require object to be in session (or eagerly loaded)
    with DbSession() as session:
        asset = session.get(Publication, identifier)

        users = [ALICE, BOB, REVIEWER]
        assert all(user_can_read(user, asset.aiod_entry) for user in users), (
            "Published assets are public"
        )


@pytest.mark.parametrize("owner", [ALICE, BOB, REVIEWER])
def test_user_can_write(owner, publication):
    identifier = register_asset(publication, owner=owner, status=EntryStatus.PUBLISHED)
    with DbSession() as session:
        asset = session.get(Publication, identifier)

        assert user_can_write(owner, asset.aiod_entry)
        others = [u for u in [ALICE, BOB, REVIEWER] if u != owner]
        assert not any(user_can_write(non_owner, asset.aiod_entry) for non_owner in others)


@pytest.mark.parametrize("owner", [ALICE, BOB, REVIEWER])
def test_user_can_administer(owner, publication):
    identifier = register_asset(publication, owner=owner, status=EntryStatus.PUBLISHED)
    with DbSession() as session:
        asset = session.get(Publication, identifier)

        assert user_can_administer(owner, asset.aiod_entry)
        others = [u for u in [ALICE, BOB, REVIEWER] if u != owner]
        assert not any(user_can_administer(non_owner, asset.aiod_entry) for non_owner in others)
