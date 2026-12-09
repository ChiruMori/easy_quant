from copy import deepcopy

from easy_quant.api.app import create_app
from tests.fakes.platform import make_test_container


def setup():
    container = make_test_container(initialize_admin=True)
    client = create_app(settings=container.settings, container=container).test_client()
    login = client.post(
        "/api/v1/auth/login", json={"username": "admin", "password": "change-this-admin-password"}
    )
    headers = {"X-CSRF-Token": login.get_json()["data"]["csrf_token"]}
    response = client.post(
        "/api/v1/admin/schedules",
        headers=headers,
        json={
            "task_type": "market-data-nightly",
            "schedule_kind": "cron",
            "schedule_expression": "0 22 * * 1-5",
            "timezone": "Asia/Shanghai",
            "enabled": True,
        },
    )
    return container, client, headers, response.get_json()["data"]


def test_active_schedule_requires_disable_and_invalid_edit_is_atomic():
    container, client, headers, item = setup()
    url = f"/api/v1/admin/schedules/{item['id']}"
    assert (
        client.patch(url, headers=headers, json={"schedule_expression": "0 21 * * 1-5"}).status_code
        == 409
    )
    assert client.patch(url, headers=headers, json={"enabled": False}).status_code == 200
    before = deepcopy(container.state.schedules[item["id"]])
    assert (
        client.patch(url, headers=headers, json={"schedule_expression": "bad"}).status_code == 400
    )
    assert container.state.schedules[item["id"]] == before
    response = client.patch(
        url,
        headers=headers,
        json={"schedule_expression": "0 21 * * 1-5", "configuration": {"end_day": "2026-09-28"}},
    )
    assert response.status_code == 200
    changed = response.get_json()["data"]
    assert changed["next_run_at"] != item["next_run_at"]
    assert changed["enabled"] is False


def test_manual_execution_is_idempotent_and_preserves_disabled_schedule():
    container, client, headers, item = setup()
    base = f"/api/v1/admin/schedules/{item['id']}"
    client.patch(base, headers=headers, json={"enabled": False})
    before = deepcopy(container.state.schedules[item["id"]])
    assert client.post(base + "/run", headers=headers).status_code == 400
    headers["Idempotency-Key"] = "manual-1"
    first = client.post(base + "/run", headers=headers)
    second = client.post(base + "/run", headers=headers)
    assert first.status_code == 202
    assert first.get_json()["data"] == second.get_json()["data"]
    assert len(container.jobs.list_all()) == 1
    assert container.jobs.list_all()[0].job_type == "market-data-collection"
    headers["Idempotency-Key"] = "another-trigger"
    third = client.post(base + "/run", headers=headers)
    assert third.get_json()["data"]["id"] == first.get_json()["data"]["id"]
    assert len(container.jobs.list_all()) == 1
    assert container.state.schedules[item["id"]] == before
    client.post("/api/v1/auth/logout", headers=headers)
    assert client.post(base + "/run", headers=headers).status_code == 401


def test_daily_update_manual_execution_uses_last_published_day():
    container, client, headers, item = setup()
    base = f"/api/v1/admin/schedules/{item['id']}"
    client.patch(base, headers=headers, json={"enabled": False})
    client.patch(
        base,
        headers=headers,
        json={"task_type": "market-data-acquisition", "configuration": {"mode": "daily-update"}},
    )
    headers["Idempotency-Key"] = "manual-2"
    response = client.post(base + "/run", headers=headers)
    job = container.jobs.get(response.get_json()["data"]["id"])
    assert job.payload["start_day"] == "2026-09-28"
    assert job.payload["end_day"] == "2026-09-28"
    assert job.payload["dataset_key"] == "daily-bars"


def test_index_schedule_supports_disabled_manual_run_and_validates_configuration():
    container, client, headers, _ = setup()
    payload = {
        "task_type": "index-daily-update",
        "enabled": False,
        "schedule_expression": "0 22 * * 1-5",
        "configuration": {},
    }
    response = client.post("/api/v1/admin/schedules", headers=headers, json=payload)
    assert response.status_code == 201
    item = response.get_json()["data"]
    before = deepcopy(container.state.schedules[item["id"]])
    headers["Idempotency-Key"] = "indices-1"
    url = f"/api/v1/admin/schedules/{item['id']}"
    first = client.post(url + "/run", headers=headers)
    second = client.post(url + "/run", headers=headers)
    assert first.status_code == 202 and first.get_json() == second.get_json()
    assert container.jobs.get(first.get_json()["data"]["id"]).job_type == "index-daily-update"
    assert container.state.schedules[item["id"]] == before
    payload["configuration"] = {"symbols": ["000001"]}
    assert client.post("/api/v1/admin/schedules", headers=headers, json=payload).status_code == 400
    assert (
        client.patch(url, headers=headers, json={"configuration": {"symbols": []}}).status_code
        == 400
    )
    assert container.state.schedules[item["id"]] == before


def test_completed_collection_rejects_reused_key_for_changed_configuration():
    from easy_quant.domain.scheduling.entities import JobStatus

    container, client, headers, item = setup()
    base = f"/api/v1/admin/schedules/{item['id']}"
    headers["Idempotency-Key"] = "finished-key"
    response = client.post(base + "/run", headers=headers)
    job = container.jobs.get(response.get_json()["data"]["id"])
    job.status = JobStatus.SUCCEEDED
    job.payload["collection"] = {"unit": 150}
    assert client.post(base + "/run", headers=headers).status_code == 202
    client.patch(base, headers=headers, json={"enabled": False})
    client.patch(base, headers=headers, json={"configuration": {"end_day": "2026-09-01"}})
    assert client.post(base + "/run", headers=headers).status_code == 409
    assert len(container.jobs.list_all()) == 1


def test_admin_can_create_and_trigger_independent_equity_schedule():
    container, client, headers, _ = setup()
    response = client.post(
        "/api/v1/admin/schedules", headers=headers, json={"task_type": "tdx-equity-enrichment"}
    )
    assert response.status_code == 201
    schedule_id = response.get_json()["data"]["id"]
    response = client.post(
        f"/api/v1/admin/schedules/{schedule_id}/run",
        headers={**headers, "Idempotency-Key": "equity"},
    )
    assert response.status_code == 202
    assert [job.job_type for job in container.jobs.list_all()] == ["tdx-equity-enrichment"]
