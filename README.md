# AT_ONTOLOGY_QUESTIONS

Компонент формирования заданий к контролируемым элементам курса/дисциплины (F_q).

## Требования

- Python 3.12, Poetry
- RabbitMQ и запущенный `at_queue`
- `AT_USER_NG` (`AuthWorker`) для авторизации
- Общая онтологическая БД (`ontology`) и БД настроек совместимости `AT_ONTOLOGY_STRUCTURE` (`structure`)
- PostgreSQL для production (SQLite для локальной разработки)

## Переменные окружения

Список и значения по умолчанию — в `.env.sample`. Основные группы:

- `DB_*` — служебная БД Django (`default`);
- `ONTOLOGY_DB_*` — общая онтологическая БД (`ontology`);
- `STRUCTURE_DB_*` — БД настроек F_s (`structure`), где хранится `OntologyModelSettings`;
- `AT_ONTOLOGY_QUESTIONS_HOST`, `AT_ONTOLOGY_QUESTIONS_PORT` — адрес сервера;
- `RABBITMQ_*` — подключение к RabbitMQ / `at_queue`;
- `SECRET_KEY`, `DEBUG`, `ALLOWED_HOSTS`, `CORS_ALLOW_ALL_ORIGINS`, `CORS_ALLOWED_ORIGINS`;
- `AT_ONTOLOGY_QUESTIONS_DEFAULT_MODELS` — имена моделей через запятую для фильтрации по умолчанию.

## Запуск и проверка

```bash
poetry install
cp .env.sample .env
poetry run python -m at_ontology_questions
poetry run python manage.py test
pre-commit run --all-files
poetry build
```

Перед запуском схема настроек `course_structure` должна быть в БД `structure` (обычно её применяет F_s; при старте выполняется идемпотентный `migrate course_structure --database=structure`).

## API

Префикс `/api/` (вопросы хранятся в общей `ontology`-БД как `VertexPropertyAssignment`, свойство вопросов берётся из `OntologyModelSettings`):

- `GET /api/ontology-models/` — модели онтологий с `compatible`/`errors` (`?compatible=true`);
- `GET /api/ontologies/?models=<имя1>,<имя2>` — `{public, personal}`; личные — только с токеном;
- `GET /api/ontologies/{id}/`, `GET /api/ontologies/{id}/tree/` — детали и дерево курса (read-only, у узлов есть `questions_count`); `GET /api/ontologies/{id}/questions/` — все вопросы онтологии списком (`id`, `element_id`, `question`, `difficulty`, `answers`, `bush`) в порядке добавления;
- `GET/POST /api/ontologies/{id}/elements/{element_id}/questions/` — список/создание вопросов элемента;
- `GET/PATCH/DELETE /api/ontologies/{id}/elements/{element_id}/questions/{question_id}/` — чтение/изменение/удаление вопроса;
- `GET/POST/PATCH/DELETE /api/ontology-model-settings/` — настройки совместимости моделей онтологий (та же `OntologyModelSettings` в БД `structure`; чтение открыто, мутации только суперпользователю с валидным токеном), `GET /api/ontology-model-settings/defaults/` — значения по умолчанию;
- `GET /api/ontology-models/{id}/vertex-types/`, `/relationship-types/`, `/properties/?type_name=...` — варианты типов/свойств из БД для селектов настроек;
- `/api/schema/`, `/api/swagger/`, `/api/redoc/` — OpenAPI/Swagger/Redoc.

Авторизация: заголовок `Authorization: Token <token>`; токен проверяется через `AuthWorker.verify_token` / `me` (`AT_USER_NG`) по `at_queue`.

Правила доступа:
- открытые онтологии (`user_id IS NULL`) доступны для просмотра и CRUD вопросов без токена;
- личные онтологии: чтение — только владельцу (иначе 404), запись — только владельцу (аноним — 401, другой пользователь — 404).

## Формат вопроса

```json
{
  "question": "Текст вопроса",
  "difficulty": 2,
  "answers": [
    {"answer": "Вариант 1", "correct": true},
    {"answer": "Вариант 2", "correct": false}
  ]
}
```

Допускается несколько правильных ответов, но нужны минимум два ответа, минимум один правильный и минимум один неправильный. Порядок вопросов — порядок добавления `PropertyAssignment`.
