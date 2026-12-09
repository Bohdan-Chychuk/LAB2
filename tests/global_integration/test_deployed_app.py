"""SVL-61: рівень L3 моделі «Пентагон» — глобальна інтеграція.

На відміну від L2 (TestClient у тому самому процесі, код просто з репозиторію) тут перевіряється
розгорнутий артефакт: контейнер з образу GHCR, uvicorn, SQLite у /data, часовий пояс UTC,
файлова система образу. Тести звертаються до нього лише через мережу.

Запуск: BASE_URL=http://127.0.0.1:8000 pytest tests/global_integration -v
Без BASE_URL тести пропускаються.
"""

import json
import os
import uuid
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

import httpx
import pytest

BASE_URL = os.getenv("BASE_URL")
TODAY = Path(__file__).resolve().parents[2] / "data" / "schedules" / "today.json"

pytestmark = [
    pytest.mark.l3,
    pytest.mark.skipif(not BASE_URL, reason="BASE_URL не задано — немає розгорнутого середовища"),
]

# Фіксований «час» далеко в майбутньому: репорти й сповіщення цих тестів не перетинаються
# з реальними діями в середовищі.
DAY = "2030-01-15"


@pytest.fixture(scope="module")
def api():
    with httpx.Client(base_url=BASE_URL, timeout=10) as client:
        yield client


def unique(prefix: str) -> str:
    return f"{prefix}-{uuid.uuid4().hex[:8]}"


def test_image_contains_web_page_and_static_assets(api):
    page = api.get("/")
    assert page.status_code == 200
    assert '<link rel="stylesheet" href="/static/style.css">' in page.text
    for path, kind in (("/static/app.js", "javascript"), ("/static/style.css", "css")):
        asset = api.get(path)
        assert asset.status_code == 200, f"{path} відсутній в образі"
        assert kind in asset.headers["content-type"]
        assert asset.content


def test_container_clock_is_kyiv_time(api):
    body = api.get("/status", params={"street": "Шевченка", "house": "10"}).json()
    server_now = datetime.fromisoformat(body["now"])
    kyiv_now = datetime.now(ZoneInfo("Europe/Kyiv")).replace(tzinfo=None)
    assert (
        abs((server_now - kyiv_now).total_seconds()) < 120
    ), f"сервер вважає зараз {server_now:%H:%M}, у Києві {kyiv_now:%H:%M}"


def test_schedule_import_is_applied_to_status(api):
    original = json.loads(TODAY.read_text(encoding="utf-8"))["queues"]
    try:
        api.post("/schedules/import", json={"queues": {"3": "05:00-06:00"}})
        changed = api.post("/schedules/import", json={"queues": {"3": "09:00-11:00"}}).json()
        assert 3 in changed["changed_queues"]

        assert api.get("/schedule/3").json()["intervals"] == [{"start": "09:00", "end": "11:00"}]
        params = {"street": "Шевченка", "house": "25"}
        during = api.get("/status", params={**params, "now": f"{DAY}T10:00"}).json()
        after = api.get("/status", params={**params, "now": f"{DAY}T12:00"}).json()
        assert during["planned"] == "off"
        assert during["next_change"] == f"{DAY}T11:00:00"
        assert after["planned"] == "on"
        assert after["next_outage"] == "2030-01-16T09:00:00"
    finally:
        api.post("/schedules/import", json={"queues": original})


def test_reports_aggregate_into_actual_status_with_antispam(api):
    address = {"street": "Зелена", "house": "7"}
    users = [unique("l3-user") for _ in range(3)]
    for minute, user in enumerate(users):
        response = api.post(
            "/reports",
            params={"now": f"{DAY}T13:0{minute}"},
            json={**address, "user_id": user, "status": "off"},
        )
        assert response.status_code == 201

    repeat = api.post(
        "/reports",
        params={"now": f"{DAY}T13:05"},
        json={**address, "user_id": users[0], "status": "off"},
    )
    assert repeat.status_code == 429

    status = api.get("/status", params={**address, "now": f"{DAY}T13:06"}).json()
    assert status["actual"] == "off"


def test_subscription_produces_notification_before_outage(api):
    user = unique("l3-sub")
    created = api.post(
        "/subscriptions",
        json={"user_id": user, "street": "Шевченка", "house": "10", "notify_before": 30},
    )
    assert created.status_code == 201
    assert created.json()["queue"] == 2

    due = api.get("/notifications/due", params={"now": f"{DAY}T11:30"}).json()
    mine = [n for n in due if n["user_id"] == user]
    assert len(mine) == 1
    assert mine[0]["outage_start"] == f"{DAY}T12:00:00"


def test_invalid_requests_are_client_errors_not_500(api):
    assert api.get("/queue", params={"street": "Неіснуюча", "house": "1"}).status_code == 404
    assert api.post("/schedules/import", json={"queues": {"1": 5}}).status_code == 422
    bad_report = {"street": "Шевченка", "house": "10", "user_id": "x", "status": "maybe"}
    assert api.post("/reports", json=bad_report).status_code == 422


def test_openapi_contract_is_published(api):
    schema = api.get("/openapi.json").json()
    assert {"/queue", "/status", "/schedules/import", "/reports"} <= set(schema["paths"])
    status_fields = schema["components"]["schemas"]["StatusOut"]["properties"]
    assert {"planned", "next_change", "next_outage", "actual"} <= set(status_fields)
