import contextlib
from typing import cast
from unittest.mock import Mock

from sqlalchemy import update
from sqlalchemy.orm.exc import DetachedInstanceError

from authentication import KeycloakUser, keycloak_openid, REVIEWER_ROLE
from database.authorization import register_user, set_permission, PermissionType
from database.model.concept.aiod_entry import EntryStatus, AIoDEntryORM
from database.model.concept.concept import AIoDConcept
from database.model.helper_functions import get_asset_by_identifier
from database.review import Submission, Review, Decision
from database.session import DbSession
from database.review import AssetReview

ALICE = KeycloakUser("Alice", set(), "alice000-0000-0000-0000-000000000000")
BOB = KeycloakUser("Bob", set(), "bob00000-0000-0000-0000-000000000000")
REVIEWER = KeycloakUser(
    "Reviewer", {cast(str, REVIEWER_ROLE)}, "reviewer-0000-0000-0000-000000000000"
)
CONNECTOR_ROLE = "platform_example"


def _register_user_in_db(user: KeycloakUser) -> KeycloakUser:
    with DbSession() as session:
        register_user(user, session)
        session.commit()
    return user


def kc_connector_with_roles(*roles: str) -> KeycloakUser:
    """Generates a connector user."""
    return KeycloakUser(
        name="Connector",
        roles={CONNECTOR_ROLE, *roles},  # type: ignore[arg-type]
        _subject_identifier="connector-sub",
    )


def kc_user_with_roles(*roles: str) -> KeycloakUser:
    """Generates a user with name 'Dummy' and identifier 'Foo' and the provided roles."""
    return KeycloakUser(
        name="Dummy",
        roles=set(roles),
        _subject_identifier="Foo",
    )


@contextlib.contextmanager
def logged_in_user(user: KeycloakUser | None = None):
    """Act as if the specified user is logged in. Without a user, a new one is generated."""
    original = keycloak_openid.introspect
    user = user or kc_user_with_roles()
    keycloak_openid.introspect = Mock(
        return_value={
            "realm_access": {"roles": user.roles},
            "resource_access": {
                "account": {"roles": ["manage-account", "manage-account-links", "view-profile"]}
            },
            "scope": "openid profile email",
            "username": user.name,
            "token_type": "Bearer",
            "active": True,
            "sub": user._subject_identifier,
        }
    )
    try:
        yield
    finally:  # Also when a test fails inside the block, or the user stays logged in for later tests
        keycloak_openid.introspect = original


def register_asset(
    asset: AIoDConcept,
    /,
    *,
    owner: KeycloakUser | None = None,
    status: EntryStatus = EntryStatus.PUBLISHED,
):
    owner = owner or kc_user_with_roles()

    try:
        if not asset.aiod_entry:
            asset.aiod_entry = AIoDEntryORM()
    except DetachedInstanceError:
        pass  # if the asset came from a database connection, it already has an entry

    with DbSession() as session:
        session.add(asset)
        session.commit()

        register_user(owner, session)
        set_permission(owner, asset.aiod_entry, session, type_=PermissionType.ADMIN)

        asset.aiod_entry.status = status
        if status in [EntryStatus.SUBMITTED, EntryStatus.PUBLISHED, EntryStatus.REJECTED]:
            submission = Submission(requestee_identifier=owner._subject_identifier)
            submission._assets.append(
                AssetReview(
                    asset_identifier=asset.identifier,
                    aiod_entry_identifier=asset.aiod_entry.identifier,
                )
            )
            session.add(submission)
            if status == EntryStatus.PUBLISHED:
                register_user(REVIEWER, session)
                review = Review(
                    decision=Decision.ACCEPTED,
                    reviewer_identifier=REVIEWER._subject_identifier,
                    comment="foo",
                )
                review.submission = submission
                session.add(review)
        session.commit()
        return asset.identifier


def bypass_reviewer_publish_everything() -> None:
    """Function to set the AIoD entry to published without a review.
    This function is a *test utility* to simplify test setups, and avoid
    e.g., authentication for get requests.
    """
    with DbSession() as session:
        session.exec(update(AIoDEntryORM).values(status=EntryStatus.PUBLISHED))
        session.commit()


def set_everything_to_draft() -> None:
    """Set every AIoD entry back to draft.
    Owners cannot change a published asset, so tests that edit an asset which the test
    setup published (e.g. through `auto_publish` or `register_asset`) call this first.
    This function is a *test utility*: the API has no way for an owner to unpublish an asset.
    """
    with DbSession() as session:
        session.exec(update(AIoDEntryORM).values(status=EntryStatus.DRAFT))
        session.commit()


def set_to_draft(*identifiers: str) -> None:
    """Set only the assets with these identifiers back to draft, see `set_everything_to_draft`."""
    with DbSession() as session:
        for identifier in identifiers:
            _, asset = get_asset_by_identifier(identifier, session)
            asset.aiod_entry.status = EntryStatus.DRAFT
        session.commit()
