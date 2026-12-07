"""
Tests for the maximum size of a request body (`[limits] max_request_bytes`), the maximum size of an
uploaded image, and what the error handlers log about the body of a rejected request.
"""

import io
import json
import logging
from http import HTTPStatus

from fastapi import FastAPI, Request
from sqlmodel import select
from starlette.testclient import TestClient

from database.model.agent.organisation import Organisation
from database.model.concept.aiod_entry import EntryStatus
from database.model.dataset.dataset import Dataset
from database.session import DbSession
from error_handling import error_handling
from middleware.body_size import MAX_REQUEST_BYTES, BodySizeLimitMiddleware
from tests.testutils.users import logged_in_user, register_asset

MB = 1024 * 1024
HEADERS = {"Authorization": "Fake token", "Content-Type": "application/json"}
TOO_LARGE = "Request body too large (max 2 MB)."


def _dataset_body(size: int) -> bytes:
    """A dataset of exactly `size` bytes: a valid name, padded with a field that is ignored."""
    body = json.dumps({"name": "dataset", "padding": ""})
    return json.dumps({"name": "dataset", "padding": "a" * (size - len(body))}).encode()


def _number_of_datasets() -> int:
    with DbSession() as session:
        return len(session.scalars(select(Dataset)).all())


def test_body_up_to_the_limit_is_handled(client: TestClient):
    with logged_in_user():
        response = client.post(
            "/datasets", content=_dataset_body(MAX_REQUEST_BYTES), headers=HEADERS
        )
    assert response.status_code == HTTPStatus.OK, response.json()


def test_body_over_the_limit_is_rejected_unread(client: TestClient):
    with logged_in_user():
        response = client.post(
            "/datasets", content=_dataset_body(MAX_REQUEST_BYTES + 1), headers=HEADERS
        )
    assert response.status_code == HTTPStatus.REQUEST_ENTITY_TOO_LARGE, response.text
    assert response.json()["detail"] == TOO_LARGE
    assert "reference" in response.json()
    assert _number_of_datasets() == 0


def test_chunked_body_over_the_limit_is_rejected(client: TestClient):
    """Without Content-Length, the size is only known while the body is read."""

    def chunks():
        for _ in range(MAX_REQUEST_BYTES // (64 * 1024) + 1):
            yield b"a" * (64 * 1024)

    with logged_in_user():
        response = client.post("/datasets", content=chunks(), headers=HEADERS)
    assert response.status_code == HTTPStatus.REQUEST_ENTITY_TOO_LARGE, response.text
    assert response.json()["detail"] == TOO_LARGE
    assert "reference" in response.json()
    assert _number_of_datasets() == 0


def test_configured_limit():
    app = FastAPI()

    @app.post("/echo")
    async def echo(request: Request):
        return {"size": len(await request.body())}

    client = TestClient(BodySizeLimitMiddleware(app, max_bytes=MB))
    assert client.post("/echo", content=b"a" * MB).json() == {"size": MB}
    response = client.post("/echo", content=b"a" * (MB + 1))
    assert response.status_code == HTTPStatus.REQUEST_ENTITY_TOO_LARGE
    assert response.json()["detail"] == "Request body too large (max 1 MB)."


def _upload_image(client: TestClient, identifier: str, size: int):
    image = b"\x89PNG" + b"a" * (size - 4)
    with logged_in_user():
        return client.post(
            f"/organisations/{identifier}/image",
            params={"name": "logo"},
            files={"file": ("logo.png", io.BytesIO(image), "image/png")},
            headers={"Authorization": "Fake token"},
        )


def test_image_of_1_mb_is_accepted(client: TestClient, organisation: Organisation):
    identifier = register_asset(organisation, status=EntryStatus.DRAFT)
    response = _upload_image(client, identifier, MB)
    assert response.status_code == HTTPStatus.OK, response.json()


def test_image_over_1_mb_is_rejected(client: TestClient, organisation: Organisation):
    identifier = register_asset(organisation, status=EntryStatus.DRAFT)
    response = _upload_image(client, identifier, MB + 1)
    assert response.status_code == HTTPStatus.REQUEST_ENTITY_TOO_LARGE, response.json()
    assert response.json()["detail"] == "File too large (max 1MB)."


def test_logged_body_of_a_rejected_request_is_shortened(client: TestClient, caplog):
    keywords = [f"keyword {i:06d}" for i in range(101)]  # one more than allowed: 422
    with logged_in_user(), caplog.at_level(logging.DEBUG):
        response = client.post(
            "/datasets", json={"name": "dataset", "keyword": keywords}, headers=HEADERS
        )
    assert response.status_code == HTTPStatus.UNPROCESSABLE_ENTITY, response.json()
    assert response.json()["reference"] in caplog.text
    assert "keyword 000000" in caplog.text, "the start of the body is logged"
    assert "keyword 000100" not in caplog.text, "the rest is not"
    assert "characters in total" in caplog.text


def test_uploaded_file_is_not_logged(client: TestClient, organisation: Organisation, caplog):
    identifier = register_asset(organisation, status=EntryStatus.DRAFT)
    with logged_in_user(), caplog.at_level(logging.DEBUG):
        response = client.post(
            f"/organisations/{identifier}/image",
            params={"name": "document"},
            files={"file": ("document.pdf", io.BytesIO(b"%PDF-1.4 secret"), "application/pdf")},
            headers={"Authorization": "Fake token"},
        )
    assert response.status_code == HTTPStatus.UNSUPPORTED_MEDIA_TYPE, response.json()
    assert response.json()["reference"] in caplog.text
    assert "<multipart body" in caplog.text
    assert "secret" not in caplog.text


def test_body_is_not_read_when_it_is_not_logged(client: TestClient, monkeypatch, caplog):
    def fail(request):
        raise AssertionError("the body should not be read when the message is not logged")

    monkeypatch.setattr(error_handling, "_get_body_content", fail)
    with logged_in_user(), caplog.at_level(logging.INFO):
        response = client.post(
            "/datasets", json={"name": "dataset", "keyword": ["k"] * 101}, headers=HEADERS
        )
        assert response.status_code == HTTPStatus.UNPROCESSABLE_ENTITY, response.json()
        response = client.get("/datasets/data_000000000000000000000000", headers=HEADERS)
        assert response.status_code == HTTPStatus.NOT_FOUND, response.json()
