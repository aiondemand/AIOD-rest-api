"""
Every field that a client sends to create an asset is described in the API documentation.
"""

import pytest
from starlette.testclient import TestClient

ASSET_SCHEMAS = [
    "CaseStudyCreate",
    "ComputationalAssetCreate",
    "ContactCreate",
    "DatasetCreate",
    "EducationalResourceCreate",
    "EventCreate",
    "ExperimentCreate",
    "MLModelCreate",
    "NewsCreate",
    "OrganisationCreate",
    "PersonCreate",
    "ProjectCreate",
    "PublicationCreate",
    "ResourceBundleCreate",
    "ServiceCreate",
    "TeamCreate",
]
NESTED_SCHEMAS = ["Address", "Distribution", "Geo", "Location", "RunnableDistribution", "Text"]
# Fields without a description so far. Remove a field from here when it gets one.
NOT_DESCRIBED_YET = {
    **{schema: {"aiod_entry"} for schema in ASSET_SCHEMAS},
    "Distribution": {"copyright", "description"},
    "RunnableDistribution": {"copyright", "description"},
}


@pytest.fixture(scope="module")
def schemas(client: TestClient) -> dict:
    return client.get("/openapi.json").json()["components"]["schemas"]


@pytest.mark.parametrize("schema", ASSET_SCHEMAS + NESTED_SCHEMAS)
def test_every_field_has_a_description(schemas: dict, schema: str):
    properties = schemas[schema]["properties"]
    undescribed = [
        name
        for name, field in properties.items()
        if not field.get("description") and name not in NOT_DESCRIBED_YET.get(schema, set())
    ]
    assert undescribed == []  # noqa: S101
