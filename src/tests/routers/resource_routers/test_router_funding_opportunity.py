import copy
from unittest.mock import Mock

from starlette.testclient import TestClient

from tests.testutils.users import logged_in_user


def test_happy_path(
    client: TestClient,
    mocked_privileged_token: Mock,
    body_resource: dict,
    auto_publish: None,
):
    body = copy.deepcopy(body_resource)
    body["headline"] = "Open call for trustworthy AI"
    body["alternative_headline"] = "Trustworthy AI grant"
    body["category"] = ["Education"]
    body["type"] = ["grant"]
    body["content"] = {"plain": "plain content"}
    body["source"] = "https://example.com/funding"
    body["opening_date"] = "2026-01-15T00:00:00"
    body["closing_date"] = "2026-03-31T23:59:59"
    body["minimum_contribution"] = 10000
    body["maximum_contribution"] = 150000
    body["announcement_page"] = "https://example.com/funding/announcement"
    body["submission_platform"] = "https://example.com/funding/submit"

    with logged_in_user():
        response = client.post(
            "/funding_opportunities", json=body, headers={"Authorization": "Fake token"}
        )
    assert response.status_code == 200, response.json()
    identifier = response.json()["identifier"]
    assert identifier.startswith("fund_")

    response = client.get(f"/funding_opportunities/{identifier}")
    assert response.status_code == 200, response.json()

    response_json = response.json()
    assert response_json["headline"] == "Open call for trustworthy AI"
    assert response_json["alternative_headline"] == "Trustworthy AI grant"
    assert response_json["source"] == "https://example.com/funding"
    assert set(response_json["category"]) == {"Education"}
    assert set(response_json["type"]) == {"grant"}
    assert response_json["content"] == {"plain": "plain content"}
    assert response_json["opening_date"] == "2026-01-15T00:00:00"
    assert response_json["closing_date"] == "2026-03-31T23:59:59"
    assert float(response_json["minimum_contribution"]) == 10000
    assert float(response_json["maximum_contribution"]) == 150000
    assert response_json["announcement_page"] == "https://example.com/funding/announcement"
    assert response_json["submission_platform"] == "https://example.com/funding/submit"
