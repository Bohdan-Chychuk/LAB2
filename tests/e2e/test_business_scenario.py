"""SVL-62: рівень L5 моделі «Пентагон» — наскрізний бізнес-сценарій.

Оператор оновлює графік → мешканець знаходить свою адресу → бачить чергу, графік і статус →
сусіди повідомляють фактичний стан → оператор знімає відключення → мешканець бачить оновлення.
У конвеєрі виконується в PRE-PROD проти розгорнутого середовища (BASE_URL), локально —
проти uvicorn з тимчасовою БД.
"""

import httpx
import pytest
from playwright.sync_api import Page, expect

pytestmark = pytest.mark.e2e

STREET, HOUSE, QUEUE = "Наукова", "3", "6"


def test_operator_resident_and_neighbours_scenario(page: Page, live_server):
    with httpx.Client(base_url=live_server, timeout=10) as operator:
        # 1. Оператор публікує графік: черга 6 без світла весь день.
        imported = operator.post(
            "/schedules/import", json={"queues": {QUEUE: "00:00-12:00, 12:00-24:00"}}
        )
        assert imported.status_code == 200

        # 2. Мешканець відкриває сайт і користується автопідказкою вулиці.
        page.goto(live_server)
        page.fill("#street", "Науко")
        expect(page.locator(f'#streets option[value="{STREET}"]')).to_have_count(1)
        page.fill("#street", STREET)
        page.fill("#house", HOUSE)
        page.click("#find")

        # 3. Бачить свою чергу, графік і плановий стан.
        expect(page.locator("#result")).to_be_visible()
        expect(page.locator("#queue")).to_have_text(QUEUE)
        expect(page.locator("#schedule")).to_contain_text("00:00")
        expect(page.locator("#status-indicator")).to_have_text("Світла немає")

        # 4. Троє сусідів повідомляють, що світло насправді є.
        for neighbour in ("l5-neighbour-1", "l5-neighbour-2", "l5-neighbour-3"):
            page.fill("#user-id", neighbour)
            page.click("#btn-on")
            expect(page.locator("#report-message")).to_contain_text(neighbour)
        expect(page.locator("#actual")).to_contain_text("світло є")

        # 5. Оператор скасовує відключення для черги 6.
        assert operator.post("/schedules/import", json={"queues": {QUEUE: ""}}).json() == {
            "changed_queues": [int(QUEUE)]
        }

        # 6. Мешканець оновлює дані й бачить, що відключень не заплановано.
        page.click("#find")
        expect(page.locator("#schedule")).to_contain_text("Відключень не заплановано")
        expect(page.locator("#status-indicator")).to_have_text("Світло є")
