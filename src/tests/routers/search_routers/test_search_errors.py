"""
Search answers without a 500 when Elasticsearch has no index for the type, or is unreachable.
"""

import logging
from http import HTTPStatus
from unittest.mock import Mock

import elastic_transport
from elasticsearch import NotFoundError
from starlette.testclient import TestClient

from routers.search_routers.elasticsearch import ElasticsearchSingleton


def _elasticsearch_raising(error: Exception) -> None:
    es = Mock()
    es.search.side_effect = error
    ElasticsearchSingleton().patch(es)


def test_search_without_index_has_no_results(client: TestClient):
    meta = elastic_transport.ApiResponseMeta(404, "1.1", elastic_transport.HttpHeaders(), 0.0, None)
    _elasticsearch_raising(
        NotFoundError("index_not_found_exception", meta, {"error": "no such index [service]"})
    )

    response = client.get("/search/services", params={"search_query": "soil"})

    assert response.status_code == HTTPStatus.OK, response.json()  # noqa: S101
    assert response.json()["total_hits"] == 0  # noqa: S101
    assert response.json()["resources"] == []  # noqa: S101


def test_search_without_elasticsearch_is_unavailable(client: TestClient, caplog):
    _elasticsearch_raising(elastic_transport.ConnectionError("Name or service not known"))

    with caplog.at_level(logging.WARNING):
        response = client.get("/search/datasets", params={"search_query": "soil"})

    assert response.status_code == HTTPStatus.SERVICE_UNAVAILABLE, response.text  # noqa: S101
    body = response.json()
    assert "Search is not available" in body["detail"]  # noqa: S101
    assert body["reference"] in caplog.text, "The reference should be in the log."  # noqa: S101
