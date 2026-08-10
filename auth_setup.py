"""
One-time (and every-7-days) OAuth setup script for the Schwab Trader API.

Run this:
  1. The first time you set up the bridge.
  2. Any time your refresh token expires (Schwab refresh tokens are valid
     for 7 days, so consider re-running this weekly, or automating it with
     a headless flow if Schwab's terms and your app registration allow it).

Usage:
    python auth_setup.py

This will:
  1. Print a Schwab login URL for you to open in a browser.
  2. Ask you to log in, approve access, and paste back the URL you were
     redirected to.
  3. Exchange the authorization code in that URL for an access token +
     refresh token, and save them to tokens.json.
"""

import base64
import json
import os
import sys
import urllib.parse

import requests
from dotenv import load_dotenv

load_dotenv()

APP_KEY = os.environ.get("SCHWAB_APP_KEY")
APP_SECRET = os.environ.get("SCHWAB_APP_SECRET")
REDIRECT_URI = os.environ.get("SCHWAB_REDIRECT_URI", "https://127.0.0.1:8182")

AUTH_URL = "https://api.schwabapi.com/v1/oauth/authorize"
TOKEN_URL = "https://api.schwabapi.com/v1/oauth/token"
TOKENS_FILE = os.path.join(os.path.dirname(__file__), "tokens.json")


def main():
    if not APP_KEY or not APP_SECRET:
        print("ERROR: SCHWAB_APP_KEY and SCHWAB_APP_SECRET must be set in your .env file.")
        sys.exit(1)

    params = {
        "client_id": APP_KEY,
        "redirect_uri": REDIRECT_URI,
        "response_type": "code",
    }
    login_url = f"{AUTH_URL}?{urllib.parse.urlencode(params)}"

    print("\n=== Step 1: Authorize this app with your Schwab account ===")
    print("Open this URL in your browser, log in, and approve access:\n")
    print(login_url)
    print("\nAfter approving, Schwab will redirect you to your redirect URI.")
    print("That page may show an error/blank page — that's expected, since")
    print("nothing is actually running there. Copy the FULL URL from your")
    print("browser's address bar after the redirect and paste it below.\n")

    redirected_url = input("Paste the full redirected URL here: ").strip()

    parsed = urllib.parse.urlparse(redirected_url)
    query = urllib.parse.parse_qs(parsed.query)

    if "code" not in query:
        print("ERROR: Could not find an authorization 'code' in that URL.")
        print("Make sure you pasted the complete URL after being redirected.")
        sys.exit(1)

    auth_code = query["code"][0]

    print("\n=== Step 2: Exchanging authorization code for tokens ===")

    basic_auth = base64.b64encode(f"{APP_KEY}:{APP_SECRET}".encode()).decode()
    headers = {
        "Authorization": f"Basic {basic_auth}",
        "Content-Type": "application/x-www-form-urlencoded",
    }
    data = {
        "grant_type": "authorization_code",
        "code": auth_code,
        "redirect_uri": REDIRECT_URI,
    }

    resp = requests.post(TOKEN_URL, headers=headers, data=data)

    if resp.status_code != 200:
        print(f"ERROR: Token exchange failed ({resp.status_code}): {resp.text}")
        sys.exit(1)

    tokens = resp.json()
    with open(TOKENS_FILE, "w") as f:
        json.dump(tokens, f, indent=2)

    print(f"\nSuccess! Tokens saved to {TOKENS_FILE}")
    print("Access token expires in ~30 minutes (auto-refreshed by the client).")
    print("Refresh token expires in ~7 days (re-run this script when it does).")


if __name__ == "__main__":
    main()
