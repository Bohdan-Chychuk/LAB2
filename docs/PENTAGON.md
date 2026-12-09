# Модель тестування «Пентагон» у конвеєрі CI/CD (додаткове завдання до ЛР № 4)

Метод: О. Кузьмич, М. Сенів. *Development of a method for automated integration of the
“Pentagon” testing model into a continuous integration and delivery pipeline for microservice
software.* EEJET, 3/2 (141), 2026. https://doi.org/10.15587/1729-4061.2026.360693

Конфігурація: [`.github/workflows/pentagon.yml`](../.github/workflows/pentagon.yml).

## Рівні «Пентагону» в СвітлоЛьвів Lite

| Рівень | Що перевіряє | Тести | Проти чого |
|---|---|---|---|
| L1 Unit | ізольована бізнес-логіка | `tests/unit` | код з репозиторію |
| L2 Local integration | API + сервіси + БД в одному процесі | `tests/integration` | TestClient, тимчасова SQLite |
| L3 Global integration | розгорнутий артефакт через мережу | `tests/global_integration` | контейнер з образу GHCR |
| L4 Fault tolerance | ін’єкція помилок, retry, circuit breaker | — | не реалізовано (поза обсягом) |
| L5 End-to-End | повний бізнес-сценарій у браузері | `tests/e2e` | розгорнуте PRE-PROD (`BASE_URL`) |
| L6 Chaos | збої інфраструктури | — | не реалізовано (поза обсягом) |

## Кумулятивний розподіл рівнів по середовищах

| Середовище | Тригер | Рівні |
|---|---|---|
| DEV | push у `dev` | L1, L2, L3 |
| TEST | push у `test` | L1, L2, L3 (+L4) |
| PRE-PROD | push у `pre-prod` | L1, L2, L3, L5 (+L6) |
| PROD | push у `prod` | L1, L2 → ручне підтвердження → Deploy → Monitoring |

Кожне наступне середовище успадковує перевірки попереднього. Зміни просуваються злиттям
`dev → test → pre-prod → prod`. Розгортання в PROD чекає підтвердження відповідальної особи
(GitHub environment `prod` з правилом *Required reviewers*).

## Кроки конвеєра

2 збірка й артефакт (образ `ghcr.io/bohdan-chychuk/lab2:<середовище>-<sha>`) → 3 статичний аналіз
→ 4 L1 → 5 L2 → 6 розгортання в середовище → 7 L3 → 9 L5. Кроки 8 (L4) і 10 (L6) методу
в системі відсутні. L3 і L5 отримують власний екземпляр середовища, піднятий з того самого
артефакту (service container), тож перевіряється саме те, що розгортається.

## Чому L3 потрібен, якщо є L1 і L2

L2 запускає застосунок з коду репозиторію в тому самому процесі, що й тести. L3 бачить
дефекти, яких у коді немає: що потрапило в образ, часовий пояс контейнера, мережа, uvicorn.
Приклад (SVL-65): правило `**/*.css` у `.dockerignore` — L1 і L2 зелені, образ збирається
й проходить health-check, але сторінка без стилів; L3 зупиняє конвеєр у DEV.

## Локальний запуск

```bash
docker build -t svitlolviv . && docker run -d -p 8000:8000 svitlolviv
BASE_URL=http://127.0.0.1:8000 pytest tests/global_integration -v --noconftest   # L3
BASE_URL=http://127.0.0.1:8000 pytest tests/e2e -v                               # L5
```
