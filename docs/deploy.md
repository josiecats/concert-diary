# Deploying and opening on a phone

## Deploy to Render

The repo has a Render Blueprint ([render.yaml](../render.yaml)) and build script ([build.sh](../build.sh)). They create a web service and a free Postgres database, generate `SECRET_KEY`, run migrations and load the demo profile.

1. Sign in at [dashboard.render.com](https://dashboard.render.com) with GitHub. Choose **New > Blueprint**, pick `josiecats/concert-diary`, and click **Apply**. Leave the Google and setlist.fm keys blank for now.
2. When the deploy finishes, open the `https://concert-diary-….onrender.com` link on any computer or phone. Log in as `demo` / `demo12345`, or sign up.

Every push to `main` redeploys. Things to know about the free plan:

- The site sleeps after about 15 minutes idle, so the first visit after that takes 30 to 60 seconds to load.
- Render's free Postgres database expires after 30 days. Upgrade it, or create a new one, before then.
- `SEED_DEMO=true` resets the demo users' diaries on each deploy. Other accounts aren't touched. Set it to `false` in the dashboard once real people are using it.
- Password-reset emails aren't sent yet (the email backend prints to the logs).
- **Google sign-in:** add `https://<your-app>.onrender.com/accounts/google/login/callback/` as a redirect URI in Google Cloud Console, then set `GOOGLE_CLIENT_ID` and `GOOGLE_CLIENT_SECRET` in the Render dashboard.
- **Admin (US-11 moderation):** set `DJANGO_SUPERUSER_USERNAME`, `DJANGO_SUPERUSER_EMAIL` and `DJANGO_SUPERUSER_PASSWORD` in the dashboard and redeploy. Then go to `/admin/`.

Production settings come from environment variables: `DEBUG=False`, `SECRET_KEY` and `DATABASE_URL`. Render's hostname is added to `ALLOWED_HOSTS` and `CSRF_TRUSTED_ORIGINS` automatically. Static files are served by WhiteNoise, and the app runs under gunicorn.

## Open it on your phone

**Same Wi-Fi, no deploy needed.** Start the server on all interfaces and open your Mac's address on the phone:

```bash
.venv/bin/python manage.py runserver 0.0.0.0:8000
ipconfig getifaddr en0        # prints something like 192.168.1.23
```

Then open `http://192.168.1.23:8000` on the phone. This only works while your Mac is on and running the server.

**Add to home screen.** In Safari (iPhone) tap Share, then *Add to Home Screen*. In Chrome (Android) tap the menu, then *Install app*. It gets the Concert Diary icon and opens without browser bars.
