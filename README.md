# Pal, a work friend for Slack

## Setup (about 10 minutes, Python 3.9+)
1. api.slack.com/apps > Create New App > From a manifest > choose a test workspace > paste `manifest.json`.
2. Basic Information > App-Level Tokens > generate one with `connections:write` (starts `xapp-`).
3. Install App > copy the Bot User OAuth Token (starts `xoxb-`).
4. Run (Windows PowerShell: use `$env:NAME="value"` instead of `export`):

       pip install -r requirements.txt
       export SLACK_BOT_TOKEN=xoxb-...
       export SLACK_APP_TOKEN=xapp-...
       python app.py

Tests (no Slack needed): `python -m unittest`

## 90-second demo script
1. Open Pal's Home tab.
2. Park something with a check-in 3 minutes ahead.
3. On any message, use "Save this as a win".
4. Wait for the check-in, press Done, and show it under wins.
5. Show the two scopes on the OAuth page.
