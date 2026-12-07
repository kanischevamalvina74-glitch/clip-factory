# PostgreSQL для веб-версии

Настольная версия хранит серии, ролики и очередь рендера в файле SQLite рядом с данными. Для сервера с
несколькими процессами API и воркерами рендера на разных машинах база должна быть общей — PostgreSQL.

## Включение

```bash
pip install "psycopg[binary]>=3.2"
export CLIPFACTORY_DATABASE_URL=postgresql://user:pass@db-host:5432/clipfactory
python -m clipfactory            # API
CLIPFACTORY_EXTERNAL_WORKERS=1 python -m clipfactory   # API без своего воркера
python -m clipfactory worker     # воркеры — та же переменная окружения
```

Таблицы создаются и дополняются (миграции) при первом подключении. Без `CLIPFACTORY_DATABASE_URL` всё работает
как раньше, на SQLite.

## Что важно знать

- Очередь: `claim` — один `UPDATE … RETURNING` с `FOR UPDATE SKIP LOCKED`, поэтому два воркера никогда не
  возьмут одну задачу и не ждут друг друга. Аренды, пульс и возврат брошенных задач — как в `docs/workers.md`.
- Соединение в режиме autocommit: каждая операция Store атомарна сама по себе.
- Файлы (MP4, предпросмотры, записи голоса) пока лежат в папке данных каждой машины. Чтобы готовый ролик был
  виден всем серверам, папку данных нужно сделать общей (сетевой диск) — или дождаться хранения в S3
  (следующий шаг дорожной карты).

## Проверка

Весь набор тестов ядра можно прогнать на PostgreSQL:

```bash
CLIPFACTORY_TEST_DATABASE_URL=postgresql://cf:cf@localhost:5432/cf python -m pytest -q
```

Каждый тест получает пустую базу (таблицы удаляются перед тестом), поэтому указывайте отдельную тестовую базу.
В CI это задача «Ядро (pytest) на PostgreSQL» с сервисом `postgres:17`.
