"""The dataset exports must work when optional values are left out of a dataset."""

import pytest
from starlette.testclient import TestClient

from tests.testutils.users import logged_in_user

FILE_URL = "https://example.com/file.csv"


def _post(client: TestClient, resource: str, body: dict) -> str:
    with logged_in_user():
        response = client.post(f"/{resource}", json=body, headers={"Authorization": "Fake token"})
    assert response.status_code == 200, response.json()
    return response.json()["identifier"]


def _export(client: TestClient, identifier: str, schema: str) -> dict:
    response = client.get(f"/datasets/{identifier}?schema={schema}")
    assert response.status_code == 200, response.json()
    return response.json()


def _nodes(export: dict, type_: str) -> list[dict]:
    return [node for node in export["@graph"] if node.get("@type") == type_]


@pytest.mark.parametrize("field", ["contact", "creator"])
def test_dcatap_leaves_out_contact_without_name(client: TestClient, auto_publish, field: str):
    nameless = _post(client, "contacts", {"email": ["a@example.com"]})
    dataset = _post(client, "datasets", {"name": "dataset", field: [nameless]})

    export = _export(client, dataset, "dcat-ap")

    assert _nodes(export, "vcard:Individual") == []
    (dataset_node,) = _nodes(export, "dcat:Dataset")
    assert dataset_node[f"dcat:{'contactPoint' if field == 'contact' else 'creator'}"] == []


def test_dcatap_takes_contact_name_from_person(client: TestClient, auto_publish):
    person = _post(client, "persons", {"name": "p", "given_name": "Ada", "surname": "Lovelace"})
    contact = _post(client, "contacts", {"person": person})
    dataset = _post(client, "datasets", {"name": "dataset", "contact": [contact]})

    export = _export(client, dataset, "dcat-ap")

    (vcard,) = _nodes(export, "vcard:Individual")
    assert vcard["vcard:fn"] == "Lovelace, Ada"
    (dataset_node,) = _nodes(export, "dcat:Dataset")
    assert dataset_node["dcat:contactPoint"] == [{"@id": vcard["@id"]}]


def test_dcatap_leaves_out_file_without_url(client: TestClient, auto_publish):
    files = [
        {"name": "no url", "checksum": "abc", "checksum_algorithm": "sha256"},
        {"name": "with url", "content_url": FILE_URL},
    ]
    dataset = _post(client, "datasets", {"name": "dataset", "distribution": files})

    export = _export(client, dataset, "dcat-ap")

    (distribution,) = _nodes(export, "dcat:Distribution")
    assert distribution["@id"] == FILE_URL
    assert _nodes(export, "spdx:Checksum") == []
    (dataset_node,) = _nodes(export, "dcat:Dataset")
    assert dataset_node["dcat:distribution"] == [{"@id": FILE_URL}]


def test_dcatap_leaves_out_checksum_without_algorithm(client: TestClient, auto_publish):
    file = {"content_url": FILE_URL, "checksum": "abc"}
    dataset = _post(client, "datasets", {"name": "dataset", "distribution": [file]})

    export = _export(client, dataset, "dcat-ap")

    (distribution,) = _nodes(export, "dcat:Distribution")
    assert "spdx:checksum" not in distribution
    assert _nodes(export, "spdx:Checksum") == []


def test_schema_dot_org_keeps_file_without_url(client: TestClient, auto_publish):
    dataset = _post(client, "datasets", {"name": "dataset", "distribution": [{"name": "no url"}]})

    export = _export(client, dataset, "schema.org")

    assert export["distribution"]["name"] == "no url"
    assert "contentUrl" not in export["distribution"]


@pytest.mark.parametrize("schema", ["dcat-ap", "schema.org"])
def test_list_export_with_incomplete_dataset(client: TestClient, auto_publish, schema: str):
    nameless = _post(client, "contacts", {"email": ["a@example.com"]})
    _post(client, "datasets", {"name": "complete"})
    _post(
        client,
        "datasets",
        {"name": "incomplete", "contact": [nameless], "distribution": [{"name": "no url"}]},
    )

    response = client.get(f"/datasets?schema={schema}")

    assert response.status_code == 200, response.json()
    assert len(response.json()) == 2


@pytest.mark.parametrize("link", ["person", "organisation"])
def test_dcatap_takes_name_of_linked_agent(client: TestClient, auto_publish, link: str):
    agent = _post(client, f"{link}s", {"name": "linked name"})
    contact = _post(client, "contacts", {link: agent})
    dataset = _post(client, "datasets", {"name": "dataset", "contact": [contact]})

    export = _export(client, dataset, "dcat-ap")

    (vcard,) = _nodes(export, "vcard:Individual")
    assert vcard["vcard:fn"] == "linked name"
