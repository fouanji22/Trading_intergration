"""
Thin wrapper around the Schwab Trader API for:
  - refreshing the access token automatically
  - resolving your plain account number to Schwab's required "account hash"
  - placing equity orders

Requires tokens.json to already exist (run auth_setup.py first).
"""

import base64
import json
import logging
import os
import threading
import time

import requests
from dotenv import load_dotenv

load_dotenv()

logger = logging.getLogger("schwab_client")

APP_KEY = os.environ.get("SCHWAB_APP_KEY")
APP_SECRET = os.environ.get("SCHWAB_APP_SECRET")
ACCOUNT_NUMBER = os.environ.get("SCHWAB_ACCOUNT_NUMBER")
LIVE_TRADING_ENABLED = os.environ.get("LIVE_TRADING_ENABLED", "false").lower() == "true"

TOKEN_URL = "https://api.schwabapi.com/v1/oauth/token"
API_BASE = "https://api.schwabapi.com/trader/v1"
TOKENS_FILE = os.path.join(os.path.dirname(__file__), "tokens.json")


class SchwabAuthError(Exception):
    pass


class SchwabClient:
    def __init__(self):
        if not APP_KEY or not APP_SECRET:
            raise SchwabAuthError("SCHWAB_APP_KEY / SCHWAB_APP_SECRET missing from environment.")
        if not ACCOUNT_NUMBER:
            raise SchwabAuthError("SCHWAB_ACCOUNT_NUMBER missing from environment.")

        self._lock = threading.Lock()
        self._tokens = self._load_tokens()
        self._account_hash = None

    # ---------------------------------------------------------------- #
    # Token management
    # ---------------------------------------------------------------- #

    def _load_tokens(self):
        if not os.path.exists(TOKENS_FILE):
            raise SchwabAuthError(
                f"{TOKENS_FILE} not found. Run `python auth_setup.py` first."
            )
        with open(TOKENS_FILE) as f:
            return json.load(f)

    def _save_tokens(self, tokens):
        with open(TOKENS_FILE, "w") as f:
            json.dump(tokens, f, indent=2)
        self._tokens = tokens

    def _refresh_access_token(self):
        """Exchange the refresh token for a new access token."""
        refresh_token = self._tokens.get("refresh_token")
        if not refresh_token:
            raise SchwabAuthError("No refresh_token available. Re-run auth_setup.py.")

        basic_auth = base64.b64encode(f"{APP_KEY}:{APP_SECRET}".encode()).decode()
        headers = {
            "Authorization": f"Basic {basic_auth}",
            "Content-Type": "application/x-www-form-urlencoded",
        }
        data = {
            "grant_type": "refresh_token",
            "refresh_token": refresh_token,
        }

        resp = requests.post(TOKEN_URL, headers=headers, data=data)
        if resp.status_code != 200:
            raise SchwabAuthError(
                f"Refresh token exchange failed ({resp.status_code}): {resp.text}. "
                "Your refresh token may have expired (they last ~7 days) — "
                "re-run auth_setup.py."
            )

        new_tokens = resp.json()
        # Schwab may not always return a new refresh_token; keep the old one if so.
        new_tokens.setdefault("refresh_token", refresh_token)
        new_tokens["obtained_at"] = time.time()
        self._save_tokens(new_tokens)
        logger.info("Schwab access token refreshed.")

    def _get_access_token(self):
        with self._lock:
            obtained_at = self._tokens.get("obtained_at", 0)
            expires_in = self._tokens.get("expires_in", 1800)
            # Refresh a little early (60s buffer) to avoid edge-of-expiry failures.
            if time.time() > obtained_at + expires_in - 60:
                self._refresh_access_token()
            return self._tokens["access_token"]

    def _auth_headers(self):
        return {
            "Authorization": f"Bearer {self._get_access_token()}",
            "Content-Type": "application/json",
        }

    # ---------------------------------------------------------------- #
    # Account resolution
    # ---------------------------------------------------------------- #

    def get_account_hash(self):
        """
        Schwab's trading endpoints require an opaque per-account hash rather
        than your plain account number. This looks it up once and caches it.
        """
        if self._account_hash:
            return self._account_hash

        resp = requests.get(f"{API_BASE}/accounts/accountNumbers", headers=self._auth_headers())
        if resp.status_code != 200:
            raise RuntimeError(f"Failed to fetch account numbers ({resp.status_code}): {resp.text}")

        mapping = resp.json()  # list of {"accountNumber": "...", "hashValue": "..."}
        for entry in mapping:
            if entry.get("accountNumber") == ACCOUNT_NUMBER:
                self._account_hash = entry["hashValue"]
                return self._account_hash

        raise RuntimeError(
            f"Account number {ACCOUNT_NUMBER} not found among accounts linked to this app: {mapping}"
        )

    # ---------------------------------------------------------------- #
    # Orders
    # ---------------------------------------------------------------- #

    def place_equity_order(self, symbol, action, quantity, order_type="MARKET", limit_price=None):
        """
        Place a simple equity order.

        symbol:      e.g. "SPY"
        action:      "BUY", "SELL", "SELL_SHORT", or "BUY_TO_COVER"
        quantity:    number of shares (int or float)
        order_type:  "MARKET" or "LIMIT"
        limit_price: required if order_type == "LIMIT"
        """
        account_hash = self.get_account_hash()

        order_leg = {
            "instruction": action.upper(),
            "quantity": quantity,
            "instrument": {"symbol": symbol.upper(), "assetType": "EQUITY"},
        }

        order_body = {
            "orderType": order_type.upper(),
            "session": "NORMAL",
            "duration": "DAY",
            "orderStrategyType": "SINGLE",
            "orderLegCollection": [order_leg],
        }

        if order_type.upper() == "LIMIT":
            if limit_price is None:
                raise ValueError("limit_price is required for LIMIT orders.")
            order_body["price"] = str(limit_price)

        if not LIVE_TRADING_ENABLED:
            logger.warning(
                "LIVE_TRADING_ENABLED is false — DRY RUN, order NOT sent to Schwab: %s",
                order_body,
            )
            return {"dry_run": True, "order_body": order_body}

        url = f"{API_BASE}/accounts/{account_hash}/orders"
        resp = requests.post(url, headers=self._auth_headers(), json=order_body)

        if resp.status_code not in (200, 201):
            raise RuntimeError(f"Order placement failed ({resp.status_code}): {resp.text}")

        # Schwab returns the new order's location in the Location header, not a JSON body.
        order_location = resp.headers.get("Location", "")
        logger.info("Order placed successfully. Location: %s", order_location)
        return {"dry_run": False, "status_code": resp.status_code, "location": order_location}
