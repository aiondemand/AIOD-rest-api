"""The number of database queries of a list request must not grow with the number of results."""

import pytest
from sqlalchemy import event
from sqlalchemy.engine import Engine
from starlette.testclient import TestClient

from tests.testutils.users import logged_in_user


def _post(client: TestClient, resource: str, body: dict) -> str:
    with logged_in_user():
        response = client.post(f"/{resource}", json=body, headers={"Authorization": "Fake token"})
    assert response.status_code == 200, response.json()
    return response.json()["identifier"]


def _get_counting_queries(client: TestClient, engine: Engine, url: str) -> tuple[list, int]:
    statements: list[str] = []

    def record(conn, cursor, statement, parameters, context, executemany):
        statements.append(statement)

    event.listen(engine, "before_cursor_execute", record)
    try:
        response = client.get(url)
    finally:
        event.remove(engine, "before_cursor_execute", record)
    assert response.status_code == 200, response.json()
    return response.json(), len(statements)


@pytest.mark.parametrize("resource", ["datasets", "publications", "news", "organisations"])
def test_list_query_count_does_not_grow(
    client: TestClient, engine: Engine, auto_publish, resource: str
):
    contact = _post(client, "contacts", {"name": "contact", "email": ["a@example.com"]})
    identifiers: list[str] = []
    counts = []
    for number_of_resources in (2, 6):
        while len(identifiers) < number_of_resources:
            body = {
                "name": f"name {len(identifiers)}",
                "description": {"plain": "text"},
                "keyword": ["a", "b"],
                "contact": [contact],
                "creator": [contact],
                # Link to the previous one, so that related assets are included too.
                "has_part": identifiers[-1:],
            }
            identifiers.append(_post(client, resource, body))
        listed, count = _get_counting_queries(client, engine, f"/{resource}")
        counts.append(count)

    assert counts[0] == counts[1], f"Queries for 2 and 6 {resource}: {counts}"
    # Loading in batches must not change what is returned.
    by_identifier = [client.get(f"/{resource}/{i['identifier']}").json() for i in listed]
    assert listed == by_identifier
