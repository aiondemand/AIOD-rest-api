"""
Tests for the checks on content provided by asset owners: content urls, html, and the review of
edits to published assets.
"""

import copy
import io
from http import HTTPStatus

import pytest
from starlette.testclient import TestClient

from authentication import ADMIN_ROLE, KeycloakUser
from database.model.agent.organisation import Organisation
from database.model.concept.aiod_entry import EntryStatus
from database.model.dataset.dataset import Dataset
from database.session import DbSession
from routers.untrusted_content import is_safe_content_url, sanitize_html
from tests.testutils.users import (
    ALICE,
    kc_connector_with_roles,
    kc_user_with_roles,
    logged_in_user,
    register_asset,
)

HEADERS = {"Authorization": "Fake token"}


@pytest.mark.parametrize(
    "url",
    [
        "https://zenodo.org/records/123/files/air.csv",
        "http://www.example.com/dataset.csv?download=1#top",
        "https://huggingface.co/datasets/x/resolve/main/data.parquet",
        "HTTPS://WWW.EXAMPLE.COM/file.csv",
        "https://8.8.8.8/file.csv",
        "https://www.example.com:8443/file.csv",
    ],
)
def test_safe_content_urls(url: str):
    assert is_safe_content_url(url)


@pytest.mark.parametrize(
    "url",
    [
        "",
        "url",
        "example.com/dataset.csv",
        "javascript:alert(1)",
        "data:text/html,<script>alert(1)</script>",
        "file:///etc/passwd",
        "ftp://example.com/file.csv",
        "https:///etc/passwd",
        "https:foo",
        "https://",
        "https://api.aiodp.eu@evil.example/file.csv",
        "https://user:password@example.com/file.csv",
        "http://localhost/admin",
        "http://localhost./admin",
        "http://foo.localhost/admin",
        "http://127.0.0.1:8080/",
        "http://127.1/",
        "http://10.0.0.5/",
        "http://192.168.1.1/",
        "http://172.16.0.1/",
        "http://169.254.169.254/latest/meta-data/",
        "http://2852039166/latest/meta-data/",
        "http://0x7f.0.0.1/",
        "http://0.0.0.0/",
        "http://[::1]/",
        "http://[::ffff:127.0.0.1]/",
        "http://[fd00::1]/",
        "https://www.example.com/file name.csv",
        "https://www.example.com/file.csv\n",
        "https://www.example.com:99999/file.csv",
    ],
)
def test_unsafe_content_urls(url: str):
    assert not is_safe_content_url(url)


@pytest.mark.parametrize(
    "html,expected",
    [
        ("<p>A <strong>formatted</strong> description.</p>", "<p>A <strong>formatted</strong> description.</p>"),
        ("<p>Hello</p><script>alert(1)</script>", "<p>Hello</p>"),
        ('<img src="x" onerror="alert(1)">', '<img src="x">'),
        ('<a href="javascript:alert(1)">click</a>', '<a rel="noopener noreferrer nofollow">click</a>'),
        (
            '<a href="https://www.example.com">link</a>',
            '<a href="https://www.example.com" rel="noopener noreferrer nofollow">link</a>',
        ),
        ('<svg onload="alert(1)"></svg>text', "text"),
        ('<iframe src="https://evil.example"></iframe>', ""),
        ('<p style="color: red" onclick="alert(1)">text</p>', "<p>text</p>"),
        ("<p>a</p><!-- comment -->", "<p>a</p>"),
    ],
)
def test_sanitize_html(html: str, expected: str):
    assert sanitize_html(html) == expected


@pytest.mark.parametrize("field", ["distribution", "media"])
@pytest.mark.parametrize("method", ["post", "put"])
def test_unsafe_content_url_is_rejected(
    client: TestClient, body_asset: dict, dataset: Dataset, field: str, method: str
):
    body = copy.deepcopy(body_asset)
    body[field][0]["content_url"] = "http://169.254.169.254/latest/meta-data/"
    identifier = register_asset(dataset)

    with logged_in_user():
        if method == "post":
            response = client.post("/datasets", json=body, headers=HEADERS)
        else:
            response = client.put(f"/datasets/{identifier}", json=body, headers=HEADERS)

    assert response.status_code == HTTPStatus.UNPROCESSABLE_ENTITY, response.json()
    assert f"`{field}[0].content_url`" in response.json()["detail"]
    with DbSession() as session:
        stored = session.get(Dataset, identifier)
        assert stored.aiod_entry.status == EntryStatus.PUBLISHED, "a rejected PUT changes nothing"


def test_html_is_sanitized_on_post_and_put(client: TestClient, body_asset: dict):
    body = copy.deepcopy(body_asset)
    body["description"] = {"html": "<p>Air quality</p><script>steal()</script>"}
    with logged_in_user():
        response = client.post("/datasets", json=body, headers=HEADERS)
        assert response.status_code == HTTPStatus.OK, response.json()
        identifier = response.json()["identifier"]
        dataset = client.get(f"/datasets/{identifier}", headers=HEADERS).json()
        assert dataset["description"]["html"] == "<p>Air quality</p>"

        body["description"] = {"html": '<p>Updated</p><img src="x" onerror="steal()">'}
        response = client.put(f"/datasets/{identifier}", json=body, headers=HEADERS)
        assert response.status_code == HTTPStatus.OK, response.json()
        dataset = client.get(f"/datasets/{identifier}", headers=HEADERS).json()
        assert dataset["description"]["html"] == '<p>Updated</p><img src="x">'


def test_content_html_is_sanitized(client: TestClient):
    body = {"name": "news", "content": {"html": "<p>News</p><script>steal()</script>"}}
    with logged_in_user():
        response = client.post("/news", json=body, headers=HEADERS)
        assert response.status_code == HTTPStatus.OK, response.json()
        news = client.get(f"/news/{response.json()['identifier']}", headers=HEADERS).json()
    assert news["content"]["html"] == "<p>News</p>"


def test_put_sets_published_asset_back_to_draft(client: TestClient, body_asset: dict, dataset: Dataset):
    identifier = register_asset(dataset)

    with logged_in_user():
        response = client.put(f"/datasets/{identifier}", json=body_asset, headers=HEADERS)
    assert response.status_code == HTTPStatus.OK, response.json()

    with DbSession() as session:
        assert session.get(Dataset, identifier).aiod_entry.status == EntryStatus.DRAFT
    response = client.get(f"/datasets/{identifier}")
    assert response.status_code == HTTPStatus.UNAUTHORIZED, "the edit is no longer public"


@pytest.mark.parametrize("role", [ADMIN_ROLE, "update_datasets"])
def test_put_by_staff_keeps_asset_published(
    client: TestClient, body_asset: dict, dataset: Dataset, role: str
):
    identifier = register_asset(dataset, owner=ALICE)

    staff = KeycloakUser("Staff", {role}, "staff000-0000-0000-0000-000000000000")
    with logged_in_user(staff):
        response = client.put(f"/datasets/{identifier}", json=body_asset, headers=HEADERS)
    assert response.status_code == HTTPStatus.OK, response.json()

    with DbSession() as session:
        assert session.get(Dataset, identifier).aiod_entry.status == EntryStatus.PUBLISHED


def test_put_by_other_role_still_sets_asset_back_to_draft(
    client: TestClient, body_asset: dict, dataset: Dataset
):
    """An `update_` role for another asset type does not exempt edits of this type."""
    identifier = register_asset(dataset)
    with logged_in_user(kc_user_with_roles("update_organisations")):
        response = client.put(f"/datasets/{identifier}", json=body_asset, headers=HEADERS)
    assert response.status_code == HTTPStatus.OK, response.json()

    with DbSession() as session:
        assert session.get(Dataset, identifier).aiod_entry.status == EntryStatus.DRAFT


def test_put_by_connector_keeps_asset_published(client: TestClient, body_asset: dict):
    body = copy.deepcopy(body_asset)
    body["platform"] = "example"
    body["platform_resource_identifier"] = "example_id"
    with logged_in_user(kc_connector_with_roles()):
        response = client.post("/datasets", json=body, headers=HEADERS)
        assert response.status_code == HTTPStatus.OK, response.json()
        identifier = response.json()["identifier"]

        body["name"] = "new name"
        response = client.put(f"/datasets/{identifier}", json=body, headers=HEADERS)
        assert response.status_code == HTTPStatus.OK, response.json()

    with DbSession() as session:
        assert session.get(Dataset, identifier).aiod_entry.status == EntryStatus.PUBLISHED


@pytest.mark.parametrize("method", ["post", "put"])
def test_image_change_sets_published_asset_back_to_draft(
    client: TestClient, organisation: Organisation, method: str
):
    identifier = register_asset(organisation)
    with logged_in_user():
        if method == "put":
            response = client.post(
                f"/organisations/{identifier}/image",
                params={"name": "logo"},
                files={"file": ("logo.png", io.BytesIO(b"\x89PNG\r\n\x1a\n..."), "image/png")},
                headers=HEADERS,
            )
            assert response.status_code == HTTPStatus.OK, response.json()
            with DbSession() as session:
                session.get(Organisation, identifier).aiod_entry.status = EntryStatus.PUBLISHED
                session.commit()

        response = getattr(client, method)(
            f"/organisations/{identifier}/image",
            params={"name": "logo"},
            files={"file": ("logo.png", io.BytesIO(b"\x89PNG\r\n\x1a\n..."), "image/png")},
            headers=HEADERS,
        )
    assert response.status_code == HTTPStatus.OK, response.json()

    with DbSession() as session:
        assert session.get(Organisation, identifier).aiod_entry.status == EntryStatus.DRAFT


def test_image_change_by_staff_keeps_asset_published(client: TestClient, organisation: Organisation):
    identifier = register_asset(organisation, owner=ALICE)
    with logged_in_user(kc_user_with_roles("update_organisations")):
        response = client.post(
            f"/organisations/{identifier}/image",
            params={"name": "logo"},
            files={"file": ("logo.png", io.BytesIO(b"\x89PNG\r\n\x1a\n..."), "image/png")},
            headers=HEADERS,
        )
    assert response.status_code == HTTPStatus.OK, response.json()

    with DbSession() as session:
        assert session.get(Organisation, identifier).aiod_entry.status == EntryStatus.PUBLISHED


@pytest.mark.parametrize(
    "stored_url,detail",
    [
        ("javascript:alert(1)", "The content url of this distribution is not a valid http(s) url."),
        ("http://169.254.169.254/latest/meta-data/", "The content url of this distribution is not a valid http(s) url."),
        (None, "This distribution has no content url."),
    ],
)
def test_content_does_not_redirect_to_unsafe_stored_url(
    client: TestClient, dataset: Dataset, stored_url: str | None, detail: str
):
    """Urls stored before they were checked on write must not be redirected to."""
    dataset.distribution[0].content_url = stored_url
    identifier = register_asset(dataset)

    response = client.get(f"/datasets/{identifier}/content", follow_redirects=False)
    assert response.status_code == HTTPStatus.NOT_FOUND, response.content
    assert response.json()["detail"] == detail


def test_content_redirects_to_safe_url(client: TestClient, dataset: Dataset):
    dataset.distribution[0].content_url = "https://www.example.com/file.csv"
    identifier = register_asset(dataset)

    response = client.get(f"/datasets/{identifier}/content", follow_redirects=False)
    assert response.status_code == HTTPStatus.SEE_OTHER
    assert response.headers["location"] == "https://www.example.com/file.csv"


def test_content_endpoint_documents_the_redirect(client: TestClient):
    openapi = client.get("openapi.json").json()
    content_paths = [path for path in openapi["paths"] if path.endswith("/datasets/{identifier}/content")]
    assert content_paths, list(openapi["paths"])
    operation = openapi["paths"][content_paths[0]]["get"]

    assert operation["description"].startswith(
        "Redirect (HTTP 303) to the `content_url` of the first distribution of a dataset."
    )
    assert "not hosted, checked or endorsed by AIoD" in operation["description"]
    assert {"303", "404", "409"} <= set(operation["responses"])
