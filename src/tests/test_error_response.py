import logging
from http import HTTPStatus
from unittest.mock import Mock

from elasticsearch import Elasticsearch
from starlette.testclient import TestClient

from error_handling.error_handling import UNEXPECTED_ERROR_DETAIL
from routers.search_routers.elasticsearch import ElasticsearchSingleton
from tests.testutils.users import logged_in_user


def test_reference_json_and_log_match(client, caplog):
    url_raises_because_dataset_does_not_exist = "/datasets/42"
    with caplog.at_level(logging.DEBUG):
        response = client.get(url_raises_because_dataset_does_not_exist).json()

    assert "reference" in response, response  # noqa: S101
    reference_in_log = response["reference"] in caplog.text
    assert reference_in_log, "The reference provided to the user should be in the log."  # noqa: S101


def test_duplicate_upload_logs_request_body(client, body_asset: dict, auto_publish: None, caplog):
    body = dict(body_asset)
    body["type"] = "storage"

    with logged_in_user():
        response = client.post(
            "/computational_assets", json=body, headers={"Authorization": "Fake token"}
        )
    assert response.status_code == 200, response.json()  # noqa: S101

    with logged_in_user(), caplog.at_level(logging.DEBUG):
        response = client.post(
            "/computational_assets",
            json={"invalid": "payload"},
            headers={"Authorization": "Fake token"},
        )

    assert response.status_code in (400, 422), response.json()  # noqa: S101
    assert "<Data Stream with unknown content>" not in caplog.text  # noqa: S101
    assert "invalid" in caplog.text  # noqa: S101


def test_unexpected_error_answers_json_with_reference(client, caplog):
    """An exception that no other handler takes, such as an Elasticsearch error in a search,
    answers the same JSON as other errors, with a reference to the log entry."""
    failing_elasticsearch = Elasticsearch("https://example.com:9200")
    failing_elasticsearch.search = Mock(side_effect=RuntimeError("index_not_found internal-host"))
    ElasticsearchSingleton().patch(failing_elasticsearch)
    # The default test client raises the exception in the test instead of returning the response
    no_raise_client = TestClient(
        client.app, base_url=str(client.base_url), raise_server_exceptions=False
    )

    with caplog.at_level(logging.ERROR):
        response = no_raise_client.get("/search/datasets", params={"search_query": "climate"})

    assert response.status_code == HTTPStatus.INTERNAL_SERVER_ERROR  # noqa: S101
    assert response.headers["content-type"] == "application/json"  # noqa: S101
    body = response.json()
    assert body["detail"] == UNEXPECTED_ERROR_DETAIL  # noqa: S101
    assert "internal-host" not in response.text, "The exception is only in the log"  # noqa: S101
    log_entry = next(r for r in caplog.records if body["reference"] in r.getMessage())
    assert log_entry.levelno == logging.ERROR  # noqa: S101
    assert "internal-host" in log_entry.getMessage()  # noqa: S101
    assert "/search/datasets" in log_entry.getMessage()  # noqa: S101
    assert log_entry.exc_info is not None, "The log has the traceback"  # noqa: S101
