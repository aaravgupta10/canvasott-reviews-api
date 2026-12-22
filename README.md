# Reviews API

A FastAPI service for exploring versioned film and TV reviews. SQLAlchemy and Alembic manage a SQLite database shared by the API and a Celery worker. Redis is the Celery broker and result backend.

## Run the demo

From the repository root, with Docker Compose v2 running, use

```sh
docker compose up --build
```

Open [Swagger UI](http://127.0.0.1:8000/docs), [category trends](http://127.0.0.1:8000/reviews/trends) or [the first page of Drama](http://127.0.0.1:8000/reviews/?category_id=1). The initialization service migrates the database and seeds it only if there are no categories. It exits after setup. The API and worker share a named database volume. `docker compose down` stops the demo and preserves the data.

The demo uses pre-labelled reviews so it runs without a paid API key. To see classification in action, follow the local setup below with `--unlabelled`.

### Check the result

The demo has 23 history rows representing 22 reviews. Drama has an older two-star version that was edited to eight stars. Its trend should show 17 reviews averaging 8.0. Documentary ranks first, and Action falls outside the top five.

Try both pages in PowerShell while the API is running.

```powershell
$root = "http://127.0.0.1:8000"
Invoke-RestMethod "$root/reviews/trends" | Format-Table
$first = Invoke-RestMethod "$root/reviews/?category_id=1"
$cursor = [Uri]::EscapeDataString($first.next_cursor)
$second = Invoke-RestMethod "$root/reviews/?category_id=1&cursor=$cursor"
$first.items.Count    # 15
$second.items.Count   # 2
$second.next_cursor   # null
```

Inspect the most recent log entries after the worker has processed the requests.

```sh
docker compose exec api python -c "from app.db import SessionLocal; from app.models import AccessLog; from sqlalchemy import select; print(SessionLocal().scalars(select(AccessLog.text).order_by(AccessLog.id.desc()).limit(5)).all())"
```

## API contract

| Request | Response |
| --- | --- |
| `GET /reviews/trends` | Array of up to five nonempty categories with `id`, `name`, `description`, `average_stars` and `total_reviews`. Ordered by average descending, then category ID ascending. |
| `GET /reviews/?category_id=1` | An object with `items` and `next_cursor`. Each item includes `id`, `text`, `stars`, `review_id`, `created_at`, `tone`, `sentiment` and `category_id`. |
| `GET /reviews/?category_id=1&cursor=...` | The next 15 or fewer items. Pass the opaque cursor back unchanged. A null cursor marks the end. |

- **Version selection.** A row qualifies only when no row with the same `review_id` has a greater `(created_at, id)` pair. The query checks all categories so a moved review disappears from its former category. The history ID breaks creation-time ties. The version index supports that lookup.
- **Pagination.** Each page reads one extra row to check for more results. The cursor identifies the category and the last returned history row. Its creation time and ID provide the exclusive upper bound for the next page. A composite index on `(category_id, created_at, id)` lets SQLite read the page in order. History is append-only apart from labels. Pages reflect edits made between requests.
- **Storage.** SQLite uses write-ahead logging so the API can read while Celery saves an access log. Keep the database on a local filesystem shared by both processes. For direct SQL imports, write `created_at` in UTC as `YYYY-MM-DD HH:MM:SS.ffffff` to keep timestamp ordering consistent.
- **Logging.** The API publishes `GET /reviews/trends` or `GET /reviews/?category_id=1` with the actual category ID and no cursor. It waits for queue publication only. The Celery task writes in its own transaction and retries transient database errors. Task results are ignored because no caller consumes them.
- **Errors.** An unknown positive category yields an empty page. Missing or invalid category IDs return 422. Malformed or mismatched cursors return 400. A broker failure or unavailable classification returns 503. The API never writes access logs inline.

## Run locally

Use Python 3.12, [uv](https://docs.astral.sh/uv/) and a running Redis server. Run all commands from the project root so the API and worker resolve the same database file. The defaults in `.env.example` work for Redis on localhost, port 6379. Copy the example to `.env` for overrides. Keep credentials out of Git.

```sh
uv sync --locked --python 3.12
uv run alembic upgrade head
uv run python -m app.seed
```

Start the worker and API in separate terminals. The solo pool also works on Windows.

```sh
uv run celery -A app.tasks:celery_app worker --pool=solo --loglevel=INFO
```

```sh
uv run uvicorn app.main:app --reload
```

### Classify an unlabelled review

On an empty local database, set `OPENAI_API_KEY` in `.env` and use `uv run python -m app.seed --unlabelled` for the seed step. For an existing demo, point `DATABASE_URL` at a fresh SQLite file, rerun the migration, then use this seed option. Request category 1. This makes a billable OpenAI request on the first read. The default model is `gpt-4o-mini`. An override must support structured JSON output.

When **both** labels are null, the API batches just those reviews on the returned page. Each input contains a temporary index, up to 4,000 characters of text and the star rating. A missing text uses the rating alone. The service validates the entire response before saving labels to the matching history rows. Conditional updates protect earlier writes. A repeat read uses the stored values. A partially labelled row is left intact.

## Verification

```sh
uv run pytest -q
uv run ruff check .
uv run ruff format --check .
uv run alembic check
```

Run the Alembic check after migrating. Pytest creates temporary databases using the actual migration. It intercepts the model request and queue publication, so it requires no API key or live services.

For a separate integration check, set `TEST_REDIS_URL` to a disposable Redis instance and run `uv run python -m tests.worker_smoke`. The check calls both endpoints before starting a worker, verifies the log is still empty, then starts Celery and verifies both exact strings in SQLite. The GitHub Actions workflow runs this check with Redis 7.

A separate CI job builds the Docker image and starts the full Compose demo on an empty volume. It checks the HTTP responses, follows the cursor across all 17 Drama reviews and verifies that the worker writes the three expected log entries.
