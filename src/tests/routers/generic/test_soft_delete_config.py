import pytest
from sqlmodel import select
from starlette.testclient import TestClient

from config import DEV_CONFIG, assert_soft_delete_configuration
from database.model.concept.aiod_entry import EntryStatus
from database.model.news.news import News
from database.session import DbSession
from tests.testutils.users import ALICE, logged_in_user, register_asset

HEADERS = {"Authorization": "Fake token"}


def test_delete_soft_deletes_by_default(client: TestClient):
    identifier = register_asset(News(name="soft-delete"), owner=ALICE, status=EntryStatus.PUBLISHED)

    with logged_in_user(ALICE):
        response = client.delete(f"/news/{identifier}", headers=HEADERS)
    assert response.status_code == 200, response.json()

    with DbSession() as session:
        stored = session.get(News, identifier)
        assert stored is not None
        assert stored.date_deleted is not None


def test_delete_hard_deletes_when_soft_delete_is_disabled(
    client: TestClient,
    monkeypatch: pytest.MonkeyPatch,
):
    monkeypatch.setitem(DEV_CONFIG, "disable_soft_delete", True)
    identifier = register_asset(News(name="hard-delete"), owner=ALICE, status=EntryStatus.PUBLISHED)

    with logged_in_user(ALICE):
        response = client.delete(f"/news/{identifier}", headers=HEADERS)
    assert response.status_code == 200, response.json()

    with DbSession() as session:
        assert session.get(News, identifier) is None
        assert session.scalars(select(News).where(News.identifier == identifier)).first() is None


def test_disable_soft_delete_requires_reload(monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setitem(DEV_CONFIG, "disable_soft_delete", True)
    monkeypatch.setitem(DEV_CONFIG, "reload", False)
    with pytest.raises(ValueError, match="dev.reload = true"):
        assert_soft_delete_configuration()


def test_disable_soft_delete_allowed_with_reload(monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setitem(DEV_CONFIG, "disable_soft_delete", True)
    monkeypatch.setitem(DEV_CONFIG, "reload", True)
    assert_soft_delete_configuration()
