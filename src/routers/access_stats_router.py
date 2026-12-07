"""
The most viewed assets, for e.g. the "Trending" section of My Library.

Views are logged by `middleware/access_log.py` for every GET of an asset, also by its owner and
also of drafts, and the log is never cleaned up. These endpoints therefore only count the views of
assets that are published and not deleted, as they are now: the identifiers of drafts are not
public, and deleted assets do not take the place of existing ones.
"""

from typing import Type

from fastapi import APIRouter, Query
from sqlalchemy import func
from sqlmodel import Session, select

from database.model.access.access_log import AssetAccessLog
from database.model.concept.aiod_entry import AIoDEntryORM, EntryStatus
from database.model.concept.concept import AIoDConcept
from database.session import DbSession
from routers.resource_routers import versioned_routers
from versioning import Version


def _asset_classes() -> dict[str, Type[AIoDConcept]]:
    """The asset class for each resource type of the log, e.g. "datasets" -> Dataset."""
    return {
        router.resource_name_plural: router.resource_class
        for router in versioned_routers[Version.LATEST]
    }


def _top_published(session: Session, resource_type: str, limit: int) -> list[tuple[str, int]]:
    """The (identifier, views) of the most viewed published assets of this type."""
    asset_class = _asset_classes().get(resource_type)
    if asset_class is None:
        return []
    views = (
        select(AssetAccessLog.asset_id, func.count().label("hits"))
        .where(AssetAccessLog.resource_type == resource_type, AssetAccessLog.status == 200)
        .group_by(AssetAccessLog.asset_id)
        .subquery("views")
    )
    stmt = (
        select(views.c.asset_id, views.c.hits)
        .join(asset_class, asset_class.identifier == views.c.asset_id)
        .join(AIoDEntryORM, AIoDEntryORM.identifier == asset_class.aiod_entry_identifier)
        .where(
            asset_class.date_deleted.is_(None),
            AIoDEntryORM.status == EntryStatus.PUBLISHED,
        )
        .order_by(views.c.hits.desc(), views.c.asset_id)
        .limit(limit)
    )
    return [(asset_id, int(hits)) for asset_id, hits in session.exec(stmt).all()]


def create(url_prefix: str = "") -> APIRouter:
    router = APIRouter(prefix=f"{url_prefix}/stats", tags=["stats"])

    # Declared before /top/{resource_type}, which would otherwise also match /top/all
    @router.get("/top/all")
    def top_all(limit_per_type: int = Query(20, ge=1, le=1000)):
        with DbSession() as session:
            return [
                {"type": resource_type, "asset": asset_id, "hits": hits}
                for resource_type in _asset_classes()
                for asset_id, hits in _top_published(session, resource_type, limit_per_type)
            ]

    @router.get("/top/{resource_type}")
    def top_assets(resource_type: str, limit: int = Query(10, ge=1, le=1000)):
        with DbSession() as session:
            rows = _top_published(session, resource_type, limit)
        return [{"asset_id": asset_id, "hits": hits} for asset_id, hits in rows]

    return router
