# Concert Diary

A "Letterboxd for concerts": log the shows you've been to, rate them, pick a Top 3 and see them on a map. Built with Django, HTMX and Tailwind. Show data is mock setlist.fm data for now. Requirements are in [PRD.md](PRD.md).

## 1. Install first

- **Python 3.11** (production runs 3.11.9). Check with `python3.11 --version`.
- **Git**, any recent version.

Nothing else: the Python packages are pinned in `requirements.txt`, and local development uses SQLite, so you don't need a database server.

## 2. Get the code

```bash
git clone https://github.com/josiecats/concert-diary.git
cd concert-diary
```

## 3. Secrets

Secrets go in a `.env` file in the project folder. It's git-ignored, so never commit it. Start from the template:

```bash
cp .env.example .env
```

| Name | Needed for | Required? |
| --- | --- | --- |
| `SECRET_KEY` | Signing sessions and cookies | In production only. Locally a dev-only key is used. |
| `GOOGLE_CLIENT_ID` | "Continue with Google" | Optional. Without it the Google button is disabled. |
| `GOOGLE_CLIENT_SECRET` | "Continue with Google" | Optional, goes with the client ID. |
| `SETLISTFM_API_KEY` | Live show search | Not used yet (mock data). |

Each value in `.env.example` is `YOUR_KEY_HERE`, which the app treats as "not set", so the copy works as-is. Replace a value only when you have a real key. On Render, set these in the service's **Environment** tab instead of a file.

## 4. Start it

```bash
python3.11 -m venv .venv
.venv/bin/pip install -r requirements-dev.txt
.venv/bin/python manage.py migrate
.venv/bin/python manage.py seed_demo      # demo accounts and shows
.venv/bin/python manage.py runserver
```

Open **http://127.0.0.1:8000**. Log in as `demo` with password `demo12345` to see a filled-in profile.

On Windows, use `.venv\Scripts\python` instead of `.venv/bin/python`.

## 5. Run the tests

```bash
.venv/bin/python manage.py test
```

All 157 tests should pass. Each user story has its own test file, such as `shows/tests/test_us4_log.py`.

## More

- [docs/deploy.md](docs/deploy.md): deploying to Render, and opening the app on a phone
- [docs/status.md](docs/status.md): screens, acceptance criteria, browser checks, decisions and known issues
