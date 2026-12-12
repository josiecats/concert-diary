# Concert Diary

## How to run it

**What it is:** "Letterboxd for concerts": a web diary where music fans log the live shows they've been to, rate and review them, pick a Top 3, and see every venue on a map.

This is the v1 prototype from [PRD.md](PRD.md), built with Django, HTMX and Tailwind and styled to match the designs in [design/](design/). Show search runs on mock setlist.fm data, so it needs no API keys.

### You need
- Python 3.11 (3.11.9 is what production runs)
- Git
- No outside accounts. Google sign-in and cloud photo storage are optional, and the app works fully without them.

### Get the code and install
```
git clone https://github.com/josiecats/concert-diary.git
cd concert-diary
python3 -m venv .venv
source .venv/bin/activate        # Windows: .venv\Scripts\activate
pip install -r requirements.txt
cp .env.example .env             # Windows: copy .env.example .env
python manage.py migrate
python manage.py seed_demo
```
`seed_demo` loads the demo accounts and shows described under [Try it](#try-it).

### Secrets
```
cp .env.example .env
```
Here is what each value is and where it comes from:

- `SECRET_KEY`: Django's signing key. Any long random string works. Make one with `python -c "import secrets; print(secrets.token_urlsafe(50))"`. Locally it can stay `change-me`.
- `DEBUG`: leave as `True` locally.
- `SETLISTFM_CLIENT`: leave as `mock`. Search then reads the sample setlists in [fixtures/demo_shows.json](fixtures/demo_shows.json) instead of calling setlist.fm.
- `SETLISTFM_API_KEY`: leave blank. In a later milestone it comes from your setlist.fm account under **Settings → API** (setlist.fm/settings/api). The mock doesn't use it.
- `GOOGLE_CLIENT_ID` and `GOOGLE_CLIENT_SECRET` (optional, for "Sign in with Google"): in Google Cloud Console go to **APIs & Services → Credentials → Create credentials → OAuth client ID**, choose *Web application*, and add `http://localhost:8000/accounts/google/login/callback/` as an authorized redirect URI. If these are blank, the Google button shows as disabled and email sign-up still works.
- `DATABASE_URL` and `CACHE_URL` (optional, commented out): connection strings for PostgreSQL and Redis. Without them the app uses a local SQLite file and an in-memory cache.
- `R2_ACCOUNT_ID`, `R2_ACCESS_KEY_ID`, `R2_SECRET_ACCESS_KEY` and `R2_BUCKET_NAME` (optional, for photo and video storage in the cloud): in the Cloudflare dashboard, the account ID is shown on the **R2** overview page. Create a private bucket under **R2 → Create bucket**, then create a token with **Object Read & Write** under **R2 → Manage API tokens** for the key ID and secret. If these are blank, uploads are saved to the local `media_uploads/` folder instead.

### Start it
```
python manage.py runserver
```
Then open http://localhost:8000.

### Try it
- **Demo account:** username `demo`, password `demo12345`. This is Mara Quinn, with 15 logged shows, ratings, 9 reviews, a Top 3, a venue map, and one user-added show that isn't on the map yet. Her public profile is at http://localhost:8000/u/demo/.
- **Second account:** username `riley`, same password, so show pages have other fans' reviews.
- **Make your own account:** click **Sign up** and use any email and password. No email is actually sent. Password-reset emails print in the terminal running the server.
- **Sample data** is loaded by `python manage.py seed_demo` in the install step. Run it again at any time to reset the demo accounts.
- **Things to search for:** the mock data has 25 setlists by 12 artists, including Mitski, Big Thief, Phoebe Bridgers, Radiohead and LCD Soundsystem. Searching for an artist not in [fixtures/demo_shows.json](fixtures/demo_shows.json) returns nothing. For those, use the **Add a show manually** link on the search page.
- **Admin site** (moderation, US-11): run `python manage.py createsuperuser`, then go to http://localhost:8000/admin/.

### Run the tests
```
python manage.py test
```
All 192 tests should pass in under a minute. They need no API keys or network access.

## More about the tests

Each user story has its own test file, with one test per acceptance criterion. Examples: `accounts/tests/test_us2_profile.py` and `shows/tests/test_us4_log.py`.

Model rules (constraints, validators, tags, deletes) are tested on their own in `shows/tests/test_models.py` and `accounts/tests/test_models.py`. `shows/tests/test_admin.py` checks that every model's admin pages load.

Each screen also has a `*_clickthrough.py` test that uses the Django test client. It follows every link, sends HTMX requests, and checks that every control and button has an accessible name.

### Browser checks (optional)

Some things the Django test client can't see: layout at 375px and 1280px, the Leaflet map, and live HTMX swaps. Those are checked in a headless browser. This needs the extra packages in `requirements-dev.txt`:

```bash
.venv/bin/pip install -r requirements-dev.txt
.venv/bin/playwright install chromium    # first time only
.venv/bin/python .claude/skills/webapp-testing/scripts/with_server.py \
  --server "exec $PWD/.venv/bin/python $PWD/manage.py runserver 127.0.0.1:8765 --noreload" --port 8765 \
  -- .venv/bin/python scripts/browser_check.py      # or name screens: profile search diary detail edit onboarding
```

- Each screen fails the check if the page scrolls sideways or the console logs an error.
- Screenshots go to [docs/screens/](docs/screens/).
- The script reseeds the demo before each logged-in check.
- Use absolute paths and `exec` in `--server`, as shown above. With relative paths the helper never sees the server come up.

## Open it on your phone

**Same Wi-Fi, no deploy needed.** Start the server on all interfaces and open your Mac's address on the phone:

```bash
.venv/bin/python manage.py runserver 0.0.0.0:8000
ipconfig getifaddr en0        # prints something like 192.168.1.23
```

Then open `http://192.168.1.23:8000` on the phone. This only works while your Mac is on and running the server.

**Add to home screen.** In Safari (iPhone) tap Share, then *Add to Home Screen*. In Chrome (Android) tap the menu, then *Install app*. It gets the Concert Diary icon and opens without browser bars.

## Deploy to Render (a public link for any device)

The repo has a Render Blueprint ([render.yaml](render.yaml)) and build script ([build.sh](build.sh)). They create a web service and a free Postgres database, generate `SECRET_KEY`, run migrations and load the demo profile.

1. Merge this work into `main` on GitHub (the Blueprint deploys `main`).
2. Sign in at [dashboard.render.com](https://dashboard.render.com) with GitHub. Choose **New > Blueprint**, pick `josiecats/concert-diary`, and click **Apply**. Leave the Google and setlist.fm keys blank for now.
3. When the deploy finishes, open the `https://concert-diary-….onrender.com` link on any computer or phone. Log in as `demo` / `demo12345`, or sign up.

Every push to `main` redeploys. Things to know about the free plan:

- The site sleeps after about 15 minutes idle, so the first visit after that takes 30 to 60 seconds to load.
- Render's free Postgres database expires after 30 days. Upgrade it, or create a new one, before then.
- `SEED_DEMO=true` resets the demo users' diaries on each deploy. Other accounts aren't touched. Set it to `false` in the dashboard once real people are using it.
- Password-reset emails aren't sent yet (the email backend prints to the logs).
- **Google sign-in:** add `https://<your-app>.onrender.com/accounts/google/login/callback/` as a redirect URI in Google Cloud Console, then set `GOOGLE_CLIENT_ID` and `GOOGLE_CLIENT_SECRET` in the Render dashboard.
- **Photos and videos (US-14):** uploads stay off until Cloudflare R2 is set up:
  1. In the Cloudflare dashboard, go to **R2 > Create bucket**. Keep it private (no public access or custom domain).
  2. Under **R2 > Manage API tokens**, create a token with **Object Read & Write**, limited to that bucket.
  3. In Render's **Environment** tab, set `R2_ACCOUNT_ID`, `R2_ACCESS_KEY_ID`, `R2_SECRET_ACCESS_KEY` and `R2_BUCKET_NAME`, then redeploy.
- **Admin (US-11 moderation):** set `DJANGO_SUPERUSER_USERNAME`, `DJANGO_SUPERUSER_EMAIL` and `DJANGO_SUPERUSER_PASSWORD` in the dashboard and redeploy. Then go to `/admin/`.

Production settings come from environment variables: `DEBUG=False`, `SECRET_KEY` and `DATABASE_URL`. Render's hostname is added to `ALLOWED_HOSTS` and `CSRF_TRUSTED_ORIGINS` automatically. Static files are served by WhiteNoise, and the app runs under gunicorn.

## Screens

| # | Screen | URL | Stories |
| --- | --- | --- | --- |
| 1 | Sign up, log in and onboarding | `/accounts/signup/`, `/accounts/login/`, `/onboarding/` | US-1 |
| 2 | Profile: header, stats, Top 3 and map | `/u/<username>/` (Top 3 editor at `/top3/`) | US-2, US-9, US-10 |
| 3 | Search and log | `/search/`, manual add at `/shows/new/` | US-3, US-4, US-5 |
| 4 | Diary | `/u/<username>/diary/` | US-6 |
| 5 | Show detail, rate and review | `/shows/<id>/` | US-7 |
| 6 | Edit or delete | `/entries/<id>/edit/` | US-8 |

All six are reachable from the header: Profile, Diary and Map tabs, a search box, *+ Log a show*, and the avatar menu (Top 3, Settings, Log out). On phones a bottom tab bar replaces the tabs: Profile, Diary, + (log a show), Map, Account.

## Acceptance criteria

Of the 35 criteria for US-1 to US-10:

- **34 pass**
- **1 needs manual timing** (US-4 median time)

A full Google sign-in with real credentials still needs one manual check. The tests cover the button and the redirect to Google.

"Pass" means an automated test covers the criterion. A name in brackets means the criterion is also confirmed in the browser check for that screen.

| Story | Criterion | Status | Evidence |
| --- | --- | --- | --- |
| US-1 | Sign-up supports email + password and Google OAuth | Pass | `test_us1_signup`: email + password, and the Google button posts to Google with the client ID from `.env`. |
| US-1 | After sign-up I land on onboarding that prompts my first log | Pass | `test_us1_signup` (onboarding) |
| US-1 | Username required, unique and used in /u/username | Pass | `test_us1_signup` |
| US-2 | Profile shows avatar, display name, bio, home city, joined date | Pass | `test_us2_profile` (profile) |
| US-2 | Stats show shows, artists, venues, cities; update on log or delete | Pass | `test_us2_profile`, `test_edit_clickthrough` (edit) |
| US-2 | A logged-out visitor can view a public profile | Pass | `test_us2_profile` (profile) |
| US-2 | New profiles start private; I can make mine public in Settings | Pass | `test_us2_profile` (`US2PrivateByDefaultTests`), `test_models` |
| US-2 | Visitors to a public profile can't edit anything on it | Pass | `test_us2_profile` (no edit controls), `test_us8_edit_delete` (404 for others) |
| US-3 | Typing an artist name returns matching events, newest first | Pass | `test_us3_search` (search) |
| US-3 | Year, venue and city filters narrow the results | Pass | `test_us3_search` |
| US-3 | Each result shows artist, date, venue and city | Pass | `test_us3_search` |
| US-3 | Results load in under 2 seconds for cached artists | Pass (mock) | `test_us3_search`: a timed cache hit, with no second fetch. Re-check against the live API. |
| US-4 | Tapping Log adds the show and confirms it on screen | Pass | `test_us4_log` (search) |
| US-4 | Logging the same event twice is blocked with a message | Pass | `test_us4_log` (409) |
| US-4 | The venue appears as a pin on my map without a page reload | Pass | `test_us4_log` (HX-Trigger), browser `search` (pin count changes, no reload) |
| US-4 | Median time from search to logged show is under 10 seconds | Manual | Needs timing in the usability test. The PRD's success metric says 20 seconds; reconcile the two. |
| US-5 | Manual form requires artist, date, venue; city required for the map | Pass | `test_us5_manual` |
| US-5 | Manual shows are marked "user-added" and appear in stats and map | Pass | `test_us5_manual`, `test_us6_diary` |
| US-6 | Diary lists every show, newest first, with rating and review snippet | Pass | `test_us6_diary` (diary) |
| US-6 | I can sort by date or rating and filter by year | Pass | `test_us6_diary` (diary) |
| US-7 | Half-star steps from 0.5 to 5; rating is optional | Pass | `test_us7_rate_review` (detail) |
| US-7 | Review is optional and up to 5,000 characters | Pass | `test_us7_rate_review` |
| US-7 | Rating and review can be added at log time or later | Pass | `test_us7_rate_review`, `test_us5_manual` |
| US-7 | My review shows on my diary entry and the show's detail page | Pass | `test_us7_rate_review` |
| US-8 | I can edit the rating and review of any show I logged | Pass | `test_us8_edit_delete` (edit) |
| US-8 | Edited reviews show an "edited" label with the date | Pass | `test_us8_edit_delete` (edit) |
| US-8 | Delete asks for confirmation, then removes from diary, stats, map, Top 3 | Pass | `test_us8_edit_delete` (edit) |
| US-8 | Only the author can edit or delete their own entries | Pass | `test_us8_edit_delete` |
| US-9 | I can choose up to 3 shows from my logged shows only | Pass | `test_us9_top3` |
| US-9 | I can reorder them by drag-and-drop or up/down controls | Pass | `test_us9_top3`: up/down controls. Drag-and-drop isn't built; the criterion allows either. |
| US-9 | Top 3 appears at the top of my profile with artist, date and venue | Pass | `test_us9_top3` (profile) |
| US-9 | Removing a show from my diary removes it from Top 3 | Pass | `test_us9_top3`, browser `edit` (No. 2 moves up to No. 1) |
| US-10 | Each venue shows one pin; multiple visits show a count | Pass | `test_us10_map` (profile) |
| US-10 | Clicking a pin lists the shows there, with date and artist | Pass | `test_us10_map` (profile popup) |
| US-10 | The map opens zoomed to fit all my pins | Pass | `test_us10_map` (bounds), browser `profile` (all pins inside the map) |
| US-10 | Shows without coordinates are listed under "Not on the map" with a fix-location option | Pass | `test_us10_map` |

**US-11 (moderation)** isn't one of the six screens. Its groundwork is in place:

- the `Report` model
- a `review_hidden` field
- Django admin actions to hide a reported review or dismiss the report
- hidden reviews stay visible only to their author

There's no report button and no US-11 tests yet.

**US-14 (photos and videos)** was added after the six screens. `test_us14_media` covers every criterion in PRD.md: types and limits, metadata stripping, HEIC, the 10-item cap, owner-only upload and delete, privacy, and file cleanup. A browser check confirmed the upload progress, the client-side size check and the mobile layout.

## Decisions made for the prototype

- **Profiles start private** (changed from public-by-default on Dec 1, 2026). Owners make them public in Settings to share the link. Accounts created before then keep their setting. The demo users are public so the landing page has something to show.
- **Private profiles** are visible to their owner only. Everyone else gets a "This profile is private" page, and the diary and map JSON return 403.
- **The spoiler flag and tags are in the data model only.** `Attendance.review_has_spoilers` and the `Tag` model exist, but there's no UI for them yet. The 8 premade tags from the design are seeded by a migration. Custom tags are max 24 characters and unique per user, and nobody can attach another user's custom tag.
- **The search page has a mini "Your map"**, so you can see a pin arrive as you log (US-4).
- **Google sign-ups choose their own username** on a final step before onboarding, rather than getting one made from their email.
- **The log URL uses the setlist.fm id** (`/shows/log/<setlist_id>/`). An event is cached in the database the first time anyone logs it.
- **"Fix location"** is offered only on venues you added yourself. You can enter a city (geocoded) or exact coordinates.
- **Additions to the PRD data model:**
  - `Attendance.review_edited_at`, because `updated_at` also changes when the Top 3 changes
  - `Attendance.review_hidden` (US-11)
  - `Event.created_by` and `Venue.created_by`, for user-added shows
  - `Attendance.review_has_spoilers` and the `tags` table (both now also in PRD.md)

## Mock data

- **[fixtures/demo_shows.json](fixtures/demo_shows.json):** 25 setlists in setlist.fm's response format, across 9 cities in 3 countries. It also holds the lookup tables the mock geocoder uses in place of Mapbox. Dates and tours are illustrative, not real setlists.
- **[services/setlistfm.py](services/setlistfm.py):** the only module that talks to setlist.fm.
  - `MockSetlistClient` answers searches from the fixture.
  - `RealSetlistClient` is a stub that already sends the `x-api-key` header.
  - Set `SETLISTFM_CLIENT=real` in `.env` to switch once it's built.

## Known issues and follow-ups

- At world zoom, pins in the same metro area overlap (the two London venues; Madison Square Garden and Brooklyn Steel), so you have to zoom in to open one. Marker clustering would fix this.
- On phones, a popup on the search page's mini-map can be clipped at the top edge.
- Tailwind runs from the CDN, which is fine for a prototype. Switch to the Tailwind CLI for faster loads and no console warning.
- The design's diary shows tag chips ("Wild crowd", "With friends"). Tags exist in the data model but have no UI yet, so the diary doesn't show them.
- Videos keep their own metadata, which can include where they were recorded. Only photos are cleaned.
- The Map tab links to the map on your profile. There's no separate full-screen map page yet.
- Password reset and the other allauth pages work and use the app layout, but their forms aren't custom-styled.
