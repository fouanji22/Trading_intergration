# Schwab ↔ TradingView Webhook Bridge

Receives TradingView alert webhooks and places the corresponding order on
your Charles Schwab brokerage account via the official Schwab Trader API.

## How it fits together

```
TradingView alert  --(HTTPS webhook POST)-->  webhook_server.py  --(Schwab Trader API)-->  Schwab account
```

## 1. Prerequisites

- A Schwab brokerage account
- A registered app at https://developer.schwab.com with the **Trader API**
  product enabled, approved for use
- Python 3.10+
- A publicly reachable HTTPS endpoint for TradingView to call (a small VPS,
  a service like Render/Railway/Fly.io, or `ngrok` for testing)

## 2. Install dependencies

```bash
python -m venv venv
source venv/bin/activate        # Windows: venv\Scripts\activate
pip install -r requirements.txt
```

## 3. Configure environment

```bash
cp .env.example .env
```

Edit `.env` and fill in:
- `SCHWAB_APP_KEY` / `SCHWAB_APP_SECRET` — from your Schwab developer app
- `SCHWAB_REDIRECT_URI` — must exactly match what you registered in the
  developer portal
- `SCHWAB_ACCOUNT_NUMBER` — your brokerage account number
- `WEBHOOK_SECRET` — a long random string only you and TradingView know
- `LIVE_TRADING_ENABLED` — leave as `false` until you've verified everything
  end-to-end; it will log orders instead of sending them

## 4. Authorize the app (one-time, and every ~7 days)

```bash
python auth_setup.py
```

This prints a Schwab login URL. Open it, log in, approve access, then paste
the redirected URL back into the terminal. This saves `tokens.json` with
your access/refresh tokens.

**Schwab refresh tokens expire after 7 days.** Re-run `auth_setup.py` when
that happens (`schwab_client.py` will raise a clear error telling you to).

## 5. Run the webhook server

```bash
python webhook_server.py
```

For local testing, expose it publicly with ngrok in another terminal:

```bash
ngrok http 5000
```

Use the `https://xxxx.ngrok.app/webhook` URL ngrok gives you as your
TradingView webhook URL.

## 6. Set up the TradingView alert

In TradingView, when creating an alert:

- **Webhook URL**: `https://<your-server>/webhook`
- **Message** (JSON):

```json
{
  "secret": "YOUR_WEBHOOK_SECRET",
  "symbol": "{{ticker}}",
  "action": "BUY",
  "quantity": 10,
  "order_type": "MARKET"
}
```

For a limit order:

```json
{
  "secret": "YOUR_WEBHOOK_SECRET",
  "symbol": "{{ticker}}",
  "action": "BUY",
  "quantity": 10,
  "order_type": "LIMIT",
  "limit_price": "{{close}}"
}
```

`action` must be one of: `BUY`, `SELL`, `SELL_SHORT`, `BUY_TO_COVER`.

You'll typically create two alerts per strategy (one with `action: BUY` for
entries, one with `action: SELL` for exits), or use Pine Script's
`strategy.entry` / `strategy.close` alert variables to drive `action`
dynamically.

## 7. Test before going live

1. Keep `LIVE_TRADING_ENABLED=false` and trigger a test alert (TradingView
   has a "Test" button on alerts, or fire a manual `curl` request — see
   below). Confirm the server logs show the correctly parsed order.
2. Only then set `LIVE_TRADING_ENABLED=true` and restart the server.
3. Start with a small quantity on a liquid symbol to confirm a real order
   actually lands in your Schwab account before trusting it with a full
   strategy.

Manual test call:

```bash
curl -X POST https://your-server/webhook \
  -H "Content-Type: application/json" \
  -d '{"secret":"YOUR_WEBHOOK_SECRET","symbol":"SPY","action":"BUY","quantity":1,"order_type":"MARKET"}'
```

## Security notes

- Never commit `.env` or `tokens.json` to version control.
- Keep `WEBHOOK_SECRET` private — anyone with it and your URL can place
  orders on your account.
- Run the server behind HTTPS (TradingView will not call plain HTTP
  webhooks reliably, and you don't want credentials/orders sent in the
  clear anyway).
- Consider IP-restricting the endpoint to TradingView's published webhook
  IP ranges if your hosting supports it.

## Limitations / things to keep in mind

- This places simple single-leg equity orders (market/limit). Options,
  multi-leg, or conditional orders would need extending `schwab_client.py`.
- Schwab's refresh token lifetime (7 days) means fully unattended, indefinite
  automation isn't possible without re-authorizing periodically.
- Network issues, Schwab API downtime, or a bad alert payload can all cause
  a missed trade — this is not a guaranteed-delivery system. Monitor logs.
- This is not investment advice — you're responsible for the strategy logic
  and the risk of any trades it places.
