# AT_ONTOLOGY_QUESTIONS

Компонент формирования заданий к контролируемым элементам курса/дисциплины (F_q).

Ролевые типы элементов и свойства вопросов разрешаются с учётом транзитивных
импортов модели онтологии.

## Требования

- Python 3.12, Poetry
- RabbitMQ и запущенный `at_queue`
- `AT_USER_NG` (`AuthWorker`) для авторизации
- Общая онтологическая БД (`ontology`) и БД настроек совместимости `AT_ONTOLOGY_STRUCTURE` (`structure`)
- PostgreSQL для production (SQLite для локальной разработки)

## Переменные окружения

Полный список и значения по умолчанию — в `.env.sample`.

| Переменная | Назначение | Значение по умолчанию |
|---|---|---|
| `DB_ENGINE` | Движок служебной БД Django (`sqlite`/`postgres`) | `sqlite` |
| `DB_NAME` | Имя/путь служебной БД (`default`) | `at_ontology_questions.sqlite3` |
| `DB_USER`, `DB_PASS`, `DB_HOST`, `DB_PORT` | Доступ к PostgreSQL для `default` | `at_ontology_questions`, `postgres`, `5432` |
| `ONTOLOGY_DB_ENGINE` | Движок общей онтологической БД (`ontology`) | `sqlite` |
| `ONTOLOGY_DB_NAME` | Имя/путь общей онтологической БД | `at_ontology.sqlite3` |
| `ONTOLOGY_DB_USER`, `ONTOLOGY_DB_PASS`, `ONTOLOGY_DB_HOST`, `ONTOLOGY_DB_PORT` | Доступ к PostgreSQL для `ontology` | `at_ontology`, `postgres`, `5432` |
| `STRUCTURE_DB_ENGINE` | Движок БД настроек F_s (`structure`) | `sqlite` |
| `STRUCTURE_DB_NAME` | Имя/путь БД настроек (`OntologyModelSettings`) | `at_ontology_structure.sqlite3` |
| `STRUCTURE_DB_USER`, `STRUCTURE_DB_PASS`, `STRUCTURE_DB_HOST`, `STRUCTURE_DB_PORT` | Доступ к PostgreSQL для `structure` | `at_ontology_structure`, `postgres`, `5432` |
| `AT_ONTOLOGY_QUESTIONS_HOST`, `AT_ONTOLOGY_QUESTIONS_PORT` | Адрес HTTP-сервера | `localhost`, `8000` |
| `SECRET_KEY`, `DEBUG`, `ALLOWED_HOSTS`, `CORS_ALLOW_ALL_ORIGINS`, `CORS_ALLOWED_ORIGINS` | Настройки Django/CORS | см. `.env.sample` |
| `AT_ONTOLOGY_QUESTIONS_DEFAULT_MODELS` | Имена моделей онтологий через запятую для фильтрации по умолчанию (пусто — все совместимые) | пусто |
| `RABBITMQ_URL`, `RABBITMQ_HOST`, `RABBITMQ_PORT`, `RABBITMQ_LOGIN`, `RABBITMQ_PASSWORD`, `RABBITMQ_VHOST`, `RABBITMQ_SSL` | Подключение к RabbitMQ / `at_queue` | `localhost`, `5672`, `guest`/`guest`, `/` |

Приоритет источников настроек: CLI-аргументы `python -m at_ontology_questions` > переменные окружения > `.env` > значения по умолчанию.

## Запуск и проверка

```bash
poetry install
cp .env.sample .env
poetry run python -m at_ontology_questions
poetry run python -m at_ontology_questions call_command <command> [args]   # Django management-команда без запуска сервера
poetry run python manage.py test
poetry run python manage.py check
poetry build
```

При старте `python -m at_ontology_questions` выполняются:
- миграции `default`, `ontology` и `course_structure` в `structure`;
- загрузка отсутствующих стандартных моделей онтологий (`normative-types`, `applied-course-discipline-types-v20_12_2026`) из пакета `at-ontology`;
- создание суперпользователя Django по `DJANGO_SUPERUSER_*` (`createsuperuser --no-input`); если переменные не заданы — fallback-создание временного суперпользователя `admin` / `1=qpALzm` в служебной БД, если его нет;
- запуск ASGI-сервера с lifespan-компонентом `ATOntologyQuestions` (`at_queue`).

Модели также можно загрузить вручную командой `load_ontology_model` (из `at-ontology`), указав путь к YAML-файлу из `at_ontology/model_definitions` (файлы внутри установленного пакета или в `AT-ONTOLOGY/at_ontology/model_definitions/`).

В production миграции общей `ontology`-БД и БД `structure` должны применяться контролируемо (например, однократно при развёртывании), чтобы несколько компонентов не запускали их одновременно. Перед первым запуском схема настроек `course_structure` должна существовать в БД `structure` (обычно её создаёт F_s).

## API

Префикс `/api/` (вопросы хранятся в общей `ontology`-БД как `VertexPropertyAssignment`, свойство вопросов берётся из `OntologyModelSettings`):

- `GET /api/ontology-models/` — модели онтологий с `compatible`/`errors` (`?compatible=true`);
- `GET /api/ontologies/?models=<имя1>,<имя2>` — `{public, personal}`; личные — только с токеном;
- `GET /api/ontologies/{id}/`, `GET /api/ontologies/{id}/tree/` — детали и дерево курса (read-only, у узлов есть `questions_count`); `GET /api/ontologies/{id}/questions/` — все вопросы онтологии списком (`id`, `element_id`, `question`, `difficulty`, `answers`, `bush`) в порядке добавления;
- `GET/POST /api/ontologies/{id}/elements/{element_id}/questions/` — список/создание вопросов элемента;
- `GET/PATCH/DELETE /api/ontologies/{id}/elements/{element_id}/questions/{question_id}/` — чтение/изменение/удаление вопроса;
- `GET/POST /api/ontology-model-settings/`, `GET/PATCH/DELETE /api/ontology-model-settings/{id}/` — настройки совместимости моделей онтологий (та же `OntologyModelSettings` в БД `structure`; чтение открыто, мутации только суперпользователю с валидным токеном), `GET /api/ontology-model-settings/defaults/` — значения по умолчанию;
- `GET /api/ontology-models/{id}/vertex-types/`, `/relationship-types/`, `/properties/?type_name=...` — варианты типов/свойств из БД для селектов настроек;
- `/api/schema/`, `/api/swagger/`, `/api/redoc/` — OpenAPI/Swagger/Redoc.

Авторизация: заголовок `Authorization: Token <token>`; токен проверяется через `AuthWorker.verify_token` / `me` (`AT_USER_NG`) по `at_queue`.

Пример запроса:

```bash
curl -H "Authorization: Token <token>" http://localhost:8000/api/ontologies/
```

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
