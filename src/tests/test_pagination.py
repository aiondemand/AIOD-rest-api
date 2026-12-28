from http import HTTPStatus
from typing import Callable

import pytest
from starlette.testclient import TestClient

from database.model.concept.aiod_entry import EntryStatus
from database.model.knowledge_asset.publication import Publication
from database.session import DbSession
from routers.user_router import _get_resources_for_user
from tests.testutils.default_instances import publication_factory  # noqa: F401
from tests.testutils.test_resource import factory_test_resource
from tests.testutils.users import ALICE, logged_in_user, register_asset


@pytest.mark.parametrize(
    ("limit", "expected_limit_value"),
    [
        (-100, 1),
        (-1, 1),
        (0, 1),
        (1001, 1000),
    ],
)
def test_resource_router_rejects_out_of_bounds_limit(
    client_test_resource: TestClient,
    limit: int,
    expected_limit_value: int,
) -> None:
    response = client_test_resource.get(f"/test_resources?limit={limit}")
    assert response.status_code == HTTPStatus.UNPROCESSABLE_ENTITY
    detail = response.json()["detail"][0]
    assert detail["loc"] == ["query", "limit"]
    assert detail["ctx"]["limit_value"] == expected_limit_value


def test_resource_router_accepts_minimum_valid_limit(client_test_resource: TestClient) -> None:
    resources = [
        factory_test_resource(
            title="resource_1",
            status=EntryStatus.PUBLISHED,
            platform_resource_identifier="101",
        ),
        factory_test_resource(
            title="resource_2",
            status=EntryStatus.PUBLISHED,
            platform_resource_identifier="102",
        ),
    ]
    with DbSession() as session:
        session.add_all(resources)
        session.commit()

    response = client_test_resource.get("/test_resources?limit=1")
    assert response.status_code == HTTPStatus.OK, response.json()
    assert len(response.json()) == 1


@pytest.mark.parametrize(
    "endpoint",
    [
        "/publications",
        "/platforms",
        "/bookmarks",
        "/user/resources",
    ],
)
@pytest.mark.parametrize("limit", [-1, 0, 1001])
def test_shared_pagination_endpoints_reject_invalid_limit(
    client: TestClient,
    endpoint: str,
    limit: int,
) -> None:
    with logged_in_user(ALICE):
        response = client.get(
            f"{endpoint}?limit={limit}",
            headers={"Authorization": "fake token"},
        )
    assert response.status_code == HTTPStatus.UNPROCESSABLE_ENTITY
    detail = response.json()["detail"][0]
    assert detail["loc"] == ["query", "limit"]


def test_openapi_schema_exposes_limit_lower_and_upper_bounds(
    client_test_resource: TestClient,
) -> None:
    schema = client_test_resource.get("/openapi.json").json()
    parameters = schema["paths"]["/test_resources"]["get"]["parameters"]
    limit_param = next(param for param in parameters if param["name"] == "limit")
    assert limit_param["schema"]["minimum"] == 1
    assert limit_param["schema"]["maximum"] == 1000


def test_get_resources_for_user_respects_zero_and_none_limits(
    publication_factory: Callable[[], Publication],  # noqa: F811
) -> None:
    register_asset(publication_factory(), owner=ALICE, status=EntryStatus.PUBLISHED)
    register_asset(publication_factory(), owner=ALICE, status=EntryStatus.PUBLISHED)

    with DbSession() as session:
        zero_limited = _get_resources_for_user(ALICE, session, limit=0)
        one_limited = _get_resources_for_user(ALICE, session, limit=1)
        unbounded = _get_resources_for_user(ALICE, session, limit=None)

    assert zero_limited["publication"] == []
    assert all(items == [] for items in zero_limited.values())
    assert len(one_limited["publication"]) == 1
    assert len(unbounded["publication"]) == 2
