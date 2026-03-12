# Strava GPT Bridge

This is a small FastAPI app you can deploy and connect to a Custom GPT Action.

## What it does
- Refreshes a Strava access token using your refresh token
- Returns recent activities
- Returns latest activity
- Returns activity detail
- Returns activity laps

## What you still need to do
1. Create a Strava developer app.
2. Generate a refresh token for your own Strava account.
3. Set these environment variables in your host:
   - `STRAVA_CLIENT_ID`
   - `STRAVA_CLIENT_SECRET`
   - `STRAVA_REFRESH_TOKEN`
4. Deploy the API somewhere public over HTTPS, for example Render or Railway.
5. Replace `https://YOUR-DEPLOYED-DOMAIN` in `openapi.json` with your real domain.
6. Import `openapi.json` into your Custom GPT as an Action.

## Local run
```bash
python -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
uvicorn app:app --reload
```

## Suggested GPT instructions for the Action
When the user asks to analyse recent runs, call the Strava bridge to fetch the latest activities and laps, then update training load, current race fitness, and threshold estimates.

## Endpoints
- `GET /health`
- `GET /athlete`
- `GET /activities?per_page=10&page=1&sport_type=Run`
- `GET /activities/latest?sport_type=Run`
- `GET /activities/{activity_id}`
- `GET /activities/{activity_id}/laps`
