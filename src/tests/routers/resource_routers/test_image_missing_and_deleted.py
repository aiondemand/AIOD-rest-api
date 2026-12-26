import datetime
import io
from http import HTTPStatus

from starlette.testclient import TestClient

from database.model.agent.organisation import Organisation
from database.model.project.project import Project
from database.session import DbSession
from tests.testutils.users import logged_in_user, register_asset


def _fake_png() -> io.BytesIO:
    fake_image = io.BytesIO(b"\x89PNG\r\n\x1a\n...")
    fake_image.name = "logo.png"
    return fake_image


def _soft_delete(resource_cls, identifier: str) -> None:
    with DbSession() as session:
        stored = session.get(resource_cls, identifier)
        stored.date_deleted = datetime.datetime.now(datetime.UTC)
        session.add(stored)
        session.commit()


def test_organisation_image_missing_resource_returns_not_found(client: TestClient):
    with logged_in_user():
        post_response = client.post(
            "/organisations/org_missing_identifier/image",
            params={"name": "logo"},
            files={"file": ("logo.png", _fake_png(), "image/png")},
            headers={"Authorization": "Fake token"},
        )
        put_response = client.put(
            "/organisations/org_missing_identifier/image",
            params={"name": "logo"},
            files={"file": ("logo.png", _fake_png(), "image/png")},
            headers={"Authorization": "Fake token"},
        )

    assert post_response.status_code == HTTPStatus.NOT_FOUND, post_response.json()
    assert put_response.status_code == HTTPStatus.NOT_FOUND, put_response.json()


def test_organisation_image_soft_deleted_resource_returns_not_found(
    client: TestClient,
    organisation: Organisation,
):
    identifier = register_asset(organisation)
    _soft_delete(Organisation, identifier)

    with logged_in_user():
        post_response = client.post(
            f"/organisations/{identifier}/image",
            params={"name": "logo"},
            files={"file": ("logo.png", _fake_png(), "image/png")},
            headers={"Authorization": "Fake token"},
        )
        put_response = client.put(
            f"/organisations/{identifier}/image",
            params={"name": "logo"},
            files={"file": ("logo.png", _fake_png(), "image/png")},
            headers={"Authorization": "Fake token"},
        )
        delete_response = client.delete(
            f"/organisations/{identifier}/image",
            params={"name": "logo"},
            headers={"Authorization": "Fake token"},
        )

    get_response = client.get(f"/organisations/{identifier}/image")
    assert post_response.status_code == HTTPStatus.NOT_FOUND, post_response.json()
    assert put_response.status_code == HTTPStatus.NOT_FOUND, put_response.json()
    assert delete_response.status_code == HTTPStatus.NOT_FOUND, delete_response.json()
    assert get_response.status_code == HTTPStatus.NOT_FOUND, get_response.json()


def test_project_image_missing_resource_returns_not_found(client: TestClient):
    with logged_in_user():
        post_response = client.post(
            "/projects/proj_missing_identifier/image",
            params={"name": "logo"},
            files={"file": ("logo.png", _fake_png(), "image/png")},
            headers={"Authorization": "Fake token"},
        )
        put_response = client.put(
            "/projects/proj_missing_identifier/image",
            params={"name": "logo"},
            files={"file": ("logo.png", _fake_png(), "image/png")},
            headers={"Authorization": "Fake token"},
        )

    assert post_response.status_code == HTTPStatus.NOT_FOUND, post_response.json()
    assert put_response.status_code == HTTPStatus.NOT_FOUND, put_response.json()


def test_project_image_soft_deleted_resource_returns_not_found(
    client: TestClient,
    project: Project,
):
    identifier = register_asset(project)
    _soft_delete(Project, identifier)

    with logged_in_user():
        post_response = client.post(
            f"/projects/{identifier}/image",
            params={"name": "logo"},
            files={"file": ("logo.png", _fake_png(), "image/png")},
            headers={"Authorization": "Fake token"},
        )

    get_response = client.get(f"/projects/{identifier}/image")
    assert post_response.status_code == HTTPStatus.NOT_FOUND, post_response.json()
    assert get_response.status_code == HTTPStatus.NOT_FOUND, get_response.json()
