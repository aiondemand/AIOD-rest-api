"""
Tests for the checks on content provided by asset owners: content urls and html.
"""

import copy
from http import HTTPStatus

import pytest
from starlette.testclient import TestClient

from database.model.concept.aiod_entry import EntryStatus
from database.model.dataset.dataset import Dataset
from database.session import DbSession
from routers.untrusted_content import is_safe_content_url, sanitize_html
from tests.testutils.users import logged_in_user, register_asset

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
        (
            "<p>A <strong>formatted</strong> description.</p>",
            "<p>A <strong>formatted</strong> description.</p>",
        ),
        ("<p>Hello</p><script>alert(1)</script>", "<p>Hello</p>"),
        ('<img src="x" onerror="alert(1)">', '<img src="x">'),
        (
            '<a href="javascript:alert(1)">click</a>',
            '<a rel="noopener noreferrer nofollow">click</a>',
        ),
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


@pytest.mark.parametrize(
    "html",
    [
        '<div class="ai4europe-summary ai4europe-summary--combined">summary</div>',
        '<div class="ai4europe-lead">lead</div>',
        '<div class="ai4europe-body"><div class="ai4europe-section-header">header</div></div>',
        '<p class="ai4europe-news--source">source</p>',
        '<figure><img src="https://www.example.com/a.jpg" alt="a">'
        '<figcaption class="ai4europe-media--copyright">© AI4Europe</figcaption></figure>',
        '<figure><figcaption class="ai4europe-media--contrast">caption</figcaption></figure>',
    ],
)
def test_sanitize_html_keeps_migrated_ai4europe_markup(html: str):
    assert sanitize_html(html) == html


@pytest.mark.parametrize(
    "html,expected",
    [
        ('<div class="ai4europe-lead row">x</div>', '<div class="ai4europe-lead">x</div>'),
        # On a tag with allowed classes, nh3 keeps an empty class attribute: it does no harm
        ('<div class="col-md-8">x</div>', '<div class="">x</div>'),
        # An allowed class on a tag it is not allowed on
        ('<p class="ai4europe-lead">x</p>', '<p class="">x</p>'),
        ('<span class="ai4europe-body">x</span>', "<span>x</span>"),
        ('<figure class="ai4europe-body" onclick="alert(1)">x</figure>', "<figure>x</figure>"),
        (
            '<figcaption class="ai4europe-media--copyright" style="color: red">x</figcaption>',
            '<figcaption class="ai4europe-media--copyright">x</figcaption>',
        ),
    ],
)
def test_sanitize_html_removes_other_classes(html: str, expected: str):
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


@pytest.mark.parametrize(
    "path,field,value,location",
    [
        ("datasets", "same_as", "www.example.com", "same_as"),
        ("datasets", "same_as", "https://www.example.com/ ", "same_as"),
        ("datasets", "same_as", "\u00a0https://www.example.com", "same_as"),
        (
            "datasets",
            "relevant_link",
            ["https://a.example", "javascript:alert(1)"],
            "relevant_link[1]",
        ),
        ("projects", "same_as", "NA", "same_as"),
        ("projects", "relevant_link", ["http://localhost/admin"], "relevant_link[0]"),
        ("projects", "funding_link", "ftp://example.com/funding", "funding_link"),
        ("events", "registration_link", "http://169.254.169.254/latest/", "registration_link"),
        ("events", "registration_link", "https://user:pw@example.com/form", "registration_link"),
    ],
)
def test_unsafe_link_is_rejected(
    client: TestClient, path: str, field: str, value: str | list[str], location: str
):
    with logged_in_user():
        response = client.post(f"/{path}", json={"name": "asset", field: value}, headers=HEADERS)
    assert response.status_code == HTTPStatus.UNPROCESSABLE_ENTITY, response.json()
    assert f"`{location}`" in response.json()["detail"]


def test_unsafe_link_is_rejected_on_put(client: TestClient, body_asset: dict, dataset: Dataset):
    body = copy.deepcopy(body_asset)
    body["same_as"] = "www.example.com"
    identifier = register_asset(dataset)
    with logged_in_user():
        response = client.put(f"/datasets/{identifier}", json=body, headers=HEADERS)
    assert response.status_code == HTTPStatus.UNPROCESSABLE_ENTITY, response.json()
    assert "`same_as`" in response.json()["detail"]
    with DbSession() as session:
        assert session.get(Dataset, identifier).same_as != "www.example.com"


@pytest.mark.parametrize(
    "path,field,value",
    [
        ("datasets", "same_as", "https://www.example.com/dataset"),
        ("datasets", "relevant_link", ["https://a.example/x", "http://b.example/y"]),
        ("projects", "funding_link", "https://cordis.europa.eu/project/id/101070000"),
        ("events", "registration_link", "https://example.com/registration-form"),
        # Empty links count as no link: connectors and existing assets send them.
        ("datasets", "same_as", ""),
        ("projects", "funding_link", ""),
        ("events", "registration_link", ""),
    ],
)
def test_safe_or_empty_link_is_accepted(
    client: TestClient, path: str, field: str, value: str | list[str]
):
    with logged_in_user():
        response = client.post(f"/{path}", json={"name": "asset", field: value}, headers=HEADERS)
        assert response.status_code == HTTPStatus.OK, response.json()
        stored = client.get(f"/{path}/{response.json()['identifier']}", headers=HEADERS).json()
    if isinstance(value, list):
        assert sorted(stored[field]) == sorted(value)
    else:
        assert stored.get(field, "") == value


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


@pytest.mark.parametrize(
    "stored_url,detail",
    [
        ("javascript:alert(1)", "The content url of this distribution is not a valid http(s) url."),
        (
            "http://169.254.169.254/latest/meta-data/",
            "The content url of this distribution is not a valid http(s) url.",
        ),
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
    content_paths = [
        path for path in openapi["paths"] if path.endswith("/datasets/{identifier}/content")
    ]
    assert content_paths, list(openapi["paths"])
    operation = openapi["paths"][content_paths[0]]["get"]

    assert operation["description"].startswith(
        "Redirect (HTTP 303) to the `content_url` of the first distribution of a dataset."
    )
    assert "not hosted, checked or endorsed by AIoD" in operation["description"]
    assert {"303", "404", "409"} <= set(operation["responses"])
