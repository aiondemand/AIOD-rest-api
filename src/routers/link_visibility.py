"""
Links between assets that are shown on both assets.

`has_part`/`is_part_of` and `relevant_resource`/`relevant_to` are stored once, in a table shared by
both assets. A link that one asset makes therefore also appears on the other asset: when news N
sets `is_part_of: [D]`, dataset D shows `has_part: [N]`, without anyone changing D.

A published asset should only change through reviewed content, so a link is only shown when the
other asset is published, or when the viewer may see that asset anyway (its owners and anyone they
shared it with, platform administrators, and reviewers for assets under submission). A link from
a draft therefore appears on a published asset once the draft is accepted.

Because hidden links are not in the response, a client that sends a GET response back with a PUT
would remove them. `keep_hidden_links` prevents that: a PUT only changes the links its sender can
see.

Each of these fields holds at most `max_items` links (1000 by default), whoever adds them: the
request body limit covers the links an asset sets itself, `raise_if_links_are_full` the links
other assets add to it.
"""

from collections import defaultdict
from http import HTTPStatus
from typing import Any, Iterable

from fastapi import HTTPException
from sqlalchemy import func, inspect
from sqlmodel import Session, select

from authentication import KeycloakUser
from database.authorization import Permission
from database.model.ai_resource.resource_table import AIResourceORM
from database.model.concept.aiod_entry import AIoDEntryORM, EntryStatus
from database.model.helper_functions import get_asset_type_by_abbreviation
from database.model.resource_read_and_create import max_items

LINK_FIELDS = ("has_part", "is_part_of", "relevant_resource", "relevant_to")


def visible_asset_identifiers(
    session: Session, identifiers: Iterable[str], user: KeycloakUser | None
) -> set[str]:
    """The subset of `identifiers` of assets that `user` may see (None: not logged in)."""
    identifiers_by_type: dict[type, set[str]] = defaultdict(set)
    asset_types = get_asset_type_by_abbreviation()
    for identifier in set(identifiers):
        asset_type = asset_types.get(identifier.split("_")[0])
        if asset_type is not None:
            identifiers_by_type[asset_type].add(identifier)

    visible: set[str] = set()
    unpublished: dict[int, str] = {}  # aiod_entry identifier -> asset identifier
    for asset_type, type_identifiers in identifiers_by_type.items():
        query = (
            select(asset_type.identifier, AIoDEntryORM.identifier, AIoDEntryORM.status)  # type: ignore[attr-defined]
            .join(AIoDEntryORM, asset_type.aiod_entry_identifier == AIoDEntryORM.identifier)  # type: ignore[attr-defined]
            .where(asset_type.identifier.in_(type_identifiers))  # type: ignore[attr-defined]
        )
        for asset_identifier, entry_identifier, entry_status in session.exec(query):
            if (
                entry_status == EntryStatus.PUBLISHED
                or (user is not None and user.is_admin)
                or (user is not None and user.is_reviewer and entry_status == EntryStatus.SUBMITTED)
            ):
                visible.add(asset_identifier)
            elif user is not None:
                unpublished[entry_identifier] = asset_identifier

    if user is not None and unpublished:
        readable = select(Permission.aiod_entry_identifier).where(
            Permission.user_identifier == user._subject_identifier,
            Permission.aiod_entry_identifier.in_(unpublished),  # type: ignore[attr-defined]
        )
        visible.update(unpublished[entry] for entry in session.exec(readable))
    return visible


def hide_unpublished_links(
    session: Session, assets: Iterable[Any], user: KeycloakUser | None
) -> None:
    """Remove, in place, the links to assets that `user` may not see from `assets`: read models,
    i.e. the response of a GET in the aiod schema."""
    assets = [asset for asset in assets if any(hasattr(asset, f) for f in LINK_FIELDS)]
    linked = {
        identifier
        for asset in assets
        for field in LINK_FIELDS
        for identifier in (getattr(asset, field, None) or [])
    }
    if not linked:
        return
    visible = visible_asset_identifiers(session, linked, user)
    for asset in assets:
        for field in LINK_FIELDS:
            identifiers = getattr(asset, field, None)
            if identifiers:
                setattr(asset, field, [i for i in identifiers if i in visible])


def keep_hidden_links(
    session: Session, resource: Any, resource_create: Any, user: KeycloakUser
) -> None:
    """Add, in place, the current links of `resource` that `user` cannot see to the links in the
    PUT body `resource_create`, so that the PUT does not remove them."""
    ai_resource = getattr(resource, "ai_resource_identifier", None)
    if ai_resource is None:
        return
    for field in LINK_FIELDS:
        requested = getattr(resource_create, field, None)
        if requested is None:
            continue
        current = [linked.identifier for linked in getattr(ai_resource, field)]
        visible = visible_asset_identifiers(session, current, user)
        hidden = [i for i in current if i not in visible and i not in requested]
        if hidden:
            setattr(resource_create, field, [*requested, *hidden])


def raise_if_linked_to_itself(identifier: str, resource_create: Any) -> None:
    """
    Raise a 422 if the PUT body `resource_create` links the asset `identifier` to itself.

    A POST does not need this check: the identifier of a new asset is generated by the server, so
    the request cannot contain it.
    """
    fields = [f for f in LINK_FIELDS if identifier in (getattr(resource_create, f, None) or [])]
    if fields:
        raise HTTPException(
            status_code=HTTPStatus.UNPROCESSABLE_ENTITY,
            detail=f"An asset cannot link to itself: remove {identifier} from {', '.join(fields)}.",
        )


def raise_if_links_are_full(session: Session, resource: Any | None, resource_create: Any) -> None:
    """
    Raise a 409 if a new link in the POST or PUT body `resource_create` would give the linked
    asset more links than its field allows. `resource` is the asset before the PUT (None on POST):
    links it already has are not new, so a PUT can always keep them.

    For example, `is_part_of: [D]` on news N adds N to the `has_part` of dataset D, so it is
    rejected when D already has the maximum number of links in `has_part`.
    """
    ai_resource = getattr(resource, "ai_resource_identifier", None)
    full = []
    for field in LINK_FIELDS:
        requested = getattr(resource_create, field, None)
        if not requested:
            continue
        current = {linked.identifier for linked in getattr(ai_resource, field, [])}
        new = set(requested) - current
        if not new:
            continue
        relationship = inspect(AIResourceORM).relationships[field]
        ((_, target_column),) = relationship.secondary_synchronize_pairs
        # The rows with the linked asset in the target column are the links of its reverse field
        reverse_field = relationship.back_populates
        maximum = max_items(reverse_field)
        counts = select(target_column, func.count()).where(target_column.in_(new))
        for identifier, count in session.execute(counts.group_by(target_column)):
            if count >= maximum:
                full.append(
                    f"Cannot link to {identifier}: it already has the maximum of {maximum} "
                    f"links in {reverse_field}."
                )
    if full:
        raise HTTPException(status_code=HTTPStatus.CONFLICT, detail=" ".join(sorted(full)))
