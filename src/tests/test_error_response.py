import logging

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


def _client_that_returns_server_errors(client):
    """The test client raises an unhandled error in the test; a deployed API answers it."""
    from starlette.testclient import TestClient

    return TestClient(client.app, base_url=str(client.base_url), raise_server_exceptions=False)


def test_unexpected_error_is_json_with_a_reference_in_the_log(client, caplog):
    from unittest.mock import Mock

    from routers.search_routers.elasticsearch import ElasticsearchSingleton

    es = Mock()
    es.search.side_effect = RuntimeError("an internal detail")
    ElasticsearchSingleton().patch(es)

    with caplog.at_level(logging.WARNING):
        response = _client_that_returns_server_errors(client).get(
            "/search/datasets", params={"search_query": "soil"}
        )

    assert response.status_code == 500, response.text  # noqa: S101
    body = response.json()
    assert set(body) == {"detail", "reference"}, body  # noqa: S101
    assert "an internal detail" not in body["detail"], "Internal details stay in the log."  # noqa: S101
    assert body["reference"] in caplog.text, "The reference should be in the log."  # noqa: S101
    assert "an internal detail" in caplog.text  # noqa: S101
