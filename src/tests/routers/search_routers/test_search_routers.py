import json
from http import HTTPStatus
from typing import Sequence
from unittest.mock import Mock

import pytest
from elasticsearch import Elasticsearch
from starlette.testclient import TestClient

import routers.search_routers as sr
from database.model.concept.aiod_entry import EntryStatus
from routers.search_routers.elasticsearch import ElasticsearchSingleton
from tests.testutils.paths import path_test_resources


@pytest.mark.parametrize("search_router", sr.router_list)
def test_search_happy_path(client: TestClient, search_router):
    mock_elasticsearch(filename_mock=f"{search_router.es_index}_search.json")

    search_service = f"/search/{search_router.resource_name_plural}"
    params = {"search_query": "description", "get_all": False}
    response = client.get(search_service, params=params)

    assert response.status_code == 200, response.json()
    resource = response.json()["resources"][0]

    assert resource["identifier"].startswith(f"{search_router.resource_class.__abbreviation__}_")
    assert resource["name"] == "A name."
    assert resource["platform"] == "A platform."
    assert resource["description"]["plain"] == "A plain text description."
    assert resource["description"]["html"] == "An html description."
    assert resource["aiod_entry"]["date_modified"] == "2023-09-01T00:00:00+00:00"
    assert resource["aiod_entry"]["status"] == EntryStatus.PUBLISHED

    global_fields = {"name", "description_plain", "description_html"}
    extra_fields = list(search_router.indexed_fields ^ global_fields)
    for field in extra_fields:
        assert resource[field]


def test_search_happy_path_get_all(client: TestClient, mocked_privileged_token: Mock):

    body = {"name": "A name.", "keyword": ["keyword1", "keyword2"]}  # keywords not indexed by ES

    response = client.post("/events", json=body, headers={"Authorization": "Fake token"})
    response.raise_for_status()
    identifier = response.json()["identifier"]
    mock_elasticsearch(filename_mock="event_search.json", identifier=identifier)

    search_service = "/search/events"
    params = {"search_query": "description", "get_all": True}
    response = client.get(search_service, params=params)

    assert response.status_code == 200, response.json()
    resource = response.json()["resources"][0]

    assert resource["identifier"] == identifier
    assert resource["name"] == "A name."
    assert set(resource["keyword"]) == {"keyword1", "keyword2"}
    # Note: because the response from elastic search is mocked, and the default state of
    # an uploaded entity is 'draft', there is now draft data in the response.
    # Normal workflow wouldn't index this.
    assert resource["aiod_entry"]["status"] == "draft"


def test_search_get_all_preserves_elasticsearch_order(
    client: TestClient, mocked_privileged_token: Mock
):
    identifiers = []
    for i in range(5):
        body = {"name": f"Event {i}", "keyword": ["keyword1"]}
        response = client.post("/events", json=body, headers={"Authorization": "Fake token"})
        response.raise_for_status()
        identifiers.append(response.json()["identifier"])

    elasticsearch_order = sorted(identifiers, reverse=True)
    mock_elasticsearch(filename_mock="event_search.json", identifiers=elasticsearch_order)

    search_service = "/search/events"
    indexed = client.get(
        search_service, params={"search_query": "description", "get_all": False, "limit": 5}
    )
    assert indexed.status_code == 200, indexed.json()
    indexed_ids = [resource["identifier"] for resource in indexed.json()["resources"]]
    assert indexed_ids == elasticsearch_order

    full = client.get(
        search_service, params={"search_query": "description", "get_all": True, "limit": 5}
    )
    assert full.status_code == 200, full.json()
    full_ids = [resource["identifier"] for resource in full.json()["resources"]]
    assert full_ids == elasticsearch_order


def test_search_get_all_not_found_in_db(client: TestClient):
    mock_elasticsearch(filename_mock="event_search.json")

    search_service = "/search/events"
    params = {"search_query": "description", "get_all": True}
    response = client.get(search_service, params=params)

    assert response.status_code == HTTPStatus.NOT_FOUND, response.json()
    assert (
        response.json()["detail"]
        == "Some resources, with identifiers evnt_VzOUHjo8ExjULfbvIxsSZB7M, "
        "could not be found in the database."
    )


@pytest.mark.parametrize("search_router", sr.router_list)
def test_search_bad_platform(client: TestClient, search_router):
    """Tests the search router bad platform error"""
    mock_elasticsearch(filename_mock=f"{search_router.es_index}_search.json")

    search_service = f"/search/{search_router.resource_name_plural}"
    params = {"search_query": "description", "platforms": ["bad_platform"]}
    response = client.get(search_service, params=params)

    assert response.status_code == HTTPStatus.BAD_REQUEST, response.json()
    err_msg = "The available platforms are"
    assert response.json()["detail"][: len(err_msg)] == err_msg


@pytest.mark.parametrize("search_router", sr.router_list)
def test_search_bad_fields(client: TestClient, search_router):
    """Tests the search router bad fields error"""
    mock_elasticsearch(filename_mock=f"{search_router.es_index}_search.json")

    search_service = f"/search/{search_router.resource_name_plural}"
    params = {"search_query": "description", "search_fields": ["bad_field"]}
    response = client.get(search_service, params=params)

    assert response.status_code == HTTPStatus.UNPROCESSABLE_ENTITY, response.json()

    assert response.json()["detail"][0]["msg"].startswith("unexpected value; permitted: ")


@pytest.mark.parametrize("search_router", sr.router_list)
def test_search_bad_limit(client: TestClient, search_router):
    """Tests the search router bad fields error"""
    mock_elasticsearch(filename_mock=f"{search_router.es_index}_search.json")

    search_service = f"/search/{search_router.resource_name_plural}"
    params = {"search_query": "description", "limit": 1001}
    response = client.get(search_service, params=params)

    assert response.status_code == HTTPStatus.UNPROCESSABLE_ENTITY, response.json()
    assert response.json()["detail"] == [
        {
            "ctx": {"limit_value": 1000},
            "loc": ["query", "limit"],
            "msg": "ensure this value is less than or equal to 1000",
            "type": "value_error.number.not_le",
        }
    ]


@pytest.mark.parametrize("search_router", sr.router_list)
def test_search_bad_offset(client: TestClient, search_router):
    """Tests the search router bad fields error"""
    mock_elasticsearch(filename_mock=f"{search_router.es_index}_search.json")

    search_service = f"/search/{search_router.resource_name_plural}"
    params = {"search_query": "description", "offset": -1}
    response = client.get(search_service, params=params)

    assert response.status_code == HTTPStatus.UNPROCESSABLE_ENTITY, response.json()
    assert response.json()["detail"] == [
        {
            "ctx": {"limit_value": 0},
            "loc": ["query", "offset"],
            "msg": "ensure this value is greater than or equal to 0",
            "type": "value_error.number.not_ge",
        }
    ]


def mock_elasticsearch(
    filename_mock: str, identifier: str = "", identifiers: Sequence[str] | None = None
):
    with open(path_test_resources() / "elasticsearch" / filename_mock, "r") as f:
        mocked_results = json.load(f)

    if identifiers:
        template = mocked_results["hits"]["hits"][0]
        hits = []
        for index, current_identifier in enumerate(identifiers):
            hit = json.loads(json.dumps(template))
            hit["_id"] = f"{template['_index']}_{index}"
            hit["_source"]["identifier"] = current_identifier
            hits.append(hit)
        mocked_results["hits"]["hits"] = hits
        mocked_results["hits"]["total"]["value"] = len(hits)
    elif identifier:
        mocked_results["hits"]["hits"][0]["_source"]["identifier"] = identifier

    mocked_elasticsearch = Elasticsearch("https://example.com:9200")
    mocked_elasticsearch.search = Mock(return_value=mocked_results)
    ElasticsearchSingleton().patch(mocked_elasticsearch)
