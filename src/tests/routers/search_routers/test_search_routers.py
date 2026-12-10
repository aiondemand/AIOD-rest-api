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
    identifier = response.json()['identifier']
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


def test_search_get_all_not_found_in_db(client: TestClient):
    mock_elasticsearch(filename_mock="event_search.json")

    search_service = "/search/events"
    params = {"search_query": "description", "get_all": True}
    response = client.get(search_service, params=params)

    assert response.status_code == HTTPStatus.NOT_FOUND, response.json()
    assert (
        response.json()["detail"]
        == "Some resources, with identifiers evnt_VzOUHjo8ExjULfbvIxsSZB7M, could not be found in the database."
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


def test_search_filters_on_date_made_public(client: TestClient):
    mocked_elasticsearch = mock_elasticsearch(filename_mock="event_search.json")

    params = {"search_query": "description", "date_made_public_after": "2026-12-02"}
    response = client.get("/search/events", params=params)

    assert response.status_code == HTTPStatus.OK, response.json()
    query = mocked_elasticsearch.search.call_args.kwargs["query"]
    assert query["bool"]["must"] == [{"range": {"date_made_public": {"gte": "2026-12-02"}}}]


def test_search_filters_on_date_changed(client: TestClient):
    """Modified or made public: an asset that matches either of the two dates is found."""
    mocked_elasticsearch = mock_elasticsearch(filename_mock="event_search.json")

    params = {"search_query": "description", "date_changed_after": "2026-12-02"}
    response = client.get("/search/events", params=params)

    assert response.status_code == HTTPStatus.OK, response.json()
    query = mocked_elasticsearch.search.call_args.kwargs["query"]
    date_range = {"gte": "2026-12-02"}
    assert query["bool"]["must"] == [
        {
            "bool": {
                "should": [
                    {"range": {"date_modified": date_range}},
                    {"range": {"date_made_public": date_range}},
                ],
                "minimum_should_match": 1,
            }
        }
    ]


@pytest.mark.parametrize("date_filter", ["date_made_public_after", "date_changed_after"])
def test_search_bad_date(client: TestClient, date_filter: str):
    mock_elasticsearch(filename_mock="event_search.json")

    params = {"search_query": "description", date_filter: "yesterday"}
    response = client.get("/search/events", params=params)

    assert response.status_code == HTTPStatus.UNPROCESSABLE_ENTITY, response.json()


def test_search_returns_date_made_public(client: TestClient):
    """Documents that were indexed before the field was added to the index do not have it."""
    params = {"search_query": "description", "get_all": False}

    mock_elasticsearch(
        filename_mock="event_search.json", source={"date_made_public": "2023-09-02T00:00:00.000Z"}
    )
    response = client.get("/search/events", params=params)
    assert response.status_code == HTTPStatus.OK, response.json()
    aiod_entry = response.json()["resources"][0]["aiod_entry"]
    assert aiod_entry["date_made_public"] == "2023-09-02T00:00:00+00:00"

    mock_elasticsearch(filename_mock="event_search.json")
    response = client.get("/search/events", params=params)
    assert response.status_code == HTTPStatus.OK, response.json()
    assert response.json()["resources"][0]["aiod_entry"].get("date_made_public") is None


def mock_elasticsearch(
    filename_mock: str, identifier: str = "", source: dict | None = None
) -> Elasticsearch:
    with open(path_test_resources() / "elasticsearch" / filename_mock, "r") as f:
        mocked_results = json.load(f)

    if identifier:
        mocked_results["hits"]["hits"][0]["_source"]["identifier"] = identifier
    if source:
        mocked_results["hits"]["hits"][0]["_source"].update(source)

    mocked_elasticsearch = Elasticsearch("https://example.com:9200")
    mocked_elasticsearch.search = Mock(return_value=mocked_results)
    ElasticsearchSingleton().patch(mocked_elasticsearch)
    return mocked_elasticsearch
