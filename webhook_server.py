"""
Webhook server that receives TradingView alert payloads and places the
corresponding order on Schwab.

Run:
    python webhook_server.py

TradingView alert "Message" field should be JSON, e.g.:

{
  "secret": "YOUR_WEBHOOK_SECRET",
  "symbol": "{{ticker}}",
  "action": "BUY",
  "quantity": 10,
  "order_type": "MARKET"
}

For a LIMIT order, add "order_type": "LIMIT" and "limit_price": "{{close}}".

In TradingView's alert setup:
  - Condition: your strategy/indicator alert condition
  - Webhook URL: https://your-server-address/webhook
  - Message: the JSON above (TradingView will substitute {{ticker}}, {{close}}, etc.)

NOTE: TradingView's built-in webhooks require a publicly reachable HTTPS URL.
For local testing, use a tunnel like ngrok (`ngrok http 5000`) and point
TradingView at the ngrok HTTPS URL + "/webhook".
"""

import logging
import os

from dotenv import load_dotenv
from flask import Flask, jsonify, request

from schwab_client import SchwabClient, SchwabAuthError

load_dotenv()

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
)
logger = logging.getLogger("webhook_server")

WEBHOOK_SECRET = os.environ.get("WEBHOOK_SECRET")
WEBHOOK_HOST = os.environ.get("WEBHOOK_HOST", "0.0.0.0")
WEBHOOK_PORT = int(os.environ.get("WEBHOOK_PORT", "5000"))

app = Flask(__name__)

try:
    schwab = SchwabClient()
except SchwabAuthError as e:
    logger.error("Failed to initialize Schwab client: %s", e)
    schwab = None

VALID_ACTIONS = {"BUY", "SELL", "SELL_SHORT", "BUY_TO_COVER"}
VALID_ORDER_TYPES = {"MARKET", "LIMIT"}


@app.route("/webhook", methods=["POST"])
def webhook():
    if schwab is None:
        return jsonify({"error": "Schwab client not initialized. Check server logs."}), 500

    payload = request.get_json(silent=True)
    if payload is None:
        logger.warning("Received non-JSON or empty payload.")
        return jsonify({"error": "Expected JSON body."}), 400

    # --- Auth check ---
    if not WEBHOOK_SECRET or payload.get("secret") != WEBHOOK_SECRET:
        logger.warning("Rejected webhook call with invalid/missing secret.")
        return jsonify({"error": "Invalid secret."}), 401

    # --- Validate required fields ---
    symbol = payload.get("symbol")
    action = str(payload.get("action", "")).upper()
    quantity = payload.get("quantity")
    order_type = str(payload.get("order_type", "MARKET")).upper()
    limit_price = payload.get("limit_price")

    errors = []
    if not symbol:
        errors.append("Missing 'symbol'.")
    if action not in VALID_ACTIONS:
        errors.append(f"'action' must be one of {sorted(VALID_ACTIONS)}.")
    if not isinstance(quantity, (int, float)) or quantity <= 0:
        errors.append("'quantity' must be a positive number.")
    if order_type not in VALID_ORDER_TYPES:
        errors.append(f"'order_type' must be one of {sorted(VALID_ORDER_TYPES)}.")
    if order_type == "LIMIT" and not limit_price:
        errors.append("'limit_price' is required when order_type is LIMIT.")

    if errors:
        logger.warning("Rejected malformed alert payload: %s", errors)
        return jsonify({"error": errors}), 400

    logger.info(
        "Received alert: symbol=%s action=%s qty=%s order_type=%s limit_price=%s",
        symbol, action, quantity, order_type, limit_price,
    )

    try:
        result = schwab.place_equity_order(
            symbol=symbol,
            action=action,
            quantity=quantity,
            order_type=order_type,
            limit_price=limit_price,
        )
    except Exception as e:
        logger.exception("Order placement failed.")
        return jsonify({"error": str(e)}), 500

    return jsonify({"status": "ok", "result": result}), 200


@app.route("/health", methods=["GET"])
def health():
    return jsonify({"status": "ok", "schwab_client_ready": schwab is not None}), 200


if __name__ == "__main__":
    if schwab is None:
        logger.error(
            "Starting server WITHOUT a working Schwab client. "
            "Fix credentials/tokens and restart before sending real alerts."
        )
    app.run(host=WEBHOOK_HOST, port=WEBHOOK_PORT)
