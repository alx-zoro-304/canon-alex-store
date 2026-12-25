# -*- coding: utf-8 -*-
"""Payment integrations.

* Paymob Accept (cards + e-wallets) — implemented against the public
  https://accept.paymob.com/api endpoints:
      POST /auth/tokens                 -> auth_token
      POST /ecommerce/orders            -> paymob order id
      POST /acceptance/payment_keys     -> payment_token (iframe)
      POST /acceptance/payments/pay     -> wallet redirect (optional)
      GET  /acceptance/iframes/{id}?payment_token=...
  Webhooks / redirect callbacks are authenticated with HMAC-SHA512 over the
  20 ordered transaction fields documented by Paymob.
* A clearly-labelled demo gateway is used whenever Paymob keys are absent so
  the whole checkout flow can be exercised without a merchant account.
"""
from __future__ import annotations

import hashlib
import hmac
import json
import secrets
import urllib.error
import urllib.request
from typing import Any

TIMEOUT = 20

# Ordered fields used for Paymob's HMAC-SHA512 calculation.
HMAC_FIELDS = [
    "amount_cents", "created_at", "currency", "error_occured", "has_parent_transaction",
    "id", "integration_id", "is_3d_secure", "is_auth", "is_capture", "is_refunded",
    "is_standalone_payment", "is_voided", "order.id", "owner", "pending",
    "source_data.pan", "source_data.sub_type", "source_data.type", "success",
]

# Query-string name -> canonical HMAC field name (redirect responses flatten order.id to order)
QUERY_ALIASES = {"order": "order.id"}


class PaymobError(Exception):
    pass


def _bool_str(value: Any) -> str:
    if isinstance(value, bool):
        return "true" if value else "false"
    if value is None:
        return ""
    return str(value)


def flatten_transaction(obj: dict) -> dict[str, Any]:
    """Flatten a Paymob transaction object into canonical HMAC field keys."""
    source = obj.get("source_data") or {}
    order = obj.get("order") or {}
    if isinstance(order, dict):
        order_id = order.get("id")
    else:
        order_id = order
    flat: dict[str, Any] = {}
    for key in ("amount_cents", "created_at", "currency", "error_occured", "has_parent_transaction",
                "id", "integration_id", "is_3d_secure", "is_auth", "is_capture", "is_refunded",
                "is_standalone_payment", "is_voided", "owner", "pending", "success"):
        flat[key] = obj.get(key)
    flat["order.id"] = order_id
    flat["source_data.pan"] = source.get("pan") if isinstance(source, dict) else None
    flat["source_data.sub_type"] = source.get("sub_type") if isinstance(source, dict) else None
    flat["source_data.type"] = source.get("type") if isinstance(source, dict) else None
    return flat


def flatten_query(args: Any) -> dict[str, Any]:
    """Flatten query-string style callback parameters (Flask request.args)."""
    flat: dict[str, Any] = {}
    for key, value in args.items():
        canonical = QUERY_ALIASES.get(key, key)
        if canonical in HMAC_FIELDS:
            flat[canonical] = value
    return flat


def compute_hmac(secret: str, flat: dict[str, Any]) -> str:
    message = "".join(_bool_str(flat.get(field)) for field in HMAC_FIELDS)
    return hmac.new(secret.encode("utf-8"), message.encode("utf-8"), hashlib.sha512).hexdigest()


def verify_hmac(secret: str, flat: dict[str, Any], received: str | None) -> bool:
    if not secret or not received:
        return False
    expected = compute_hmac(secret, flat)
    return hmac.compare_digest(expected.lower(), str(received).strip().lower())


def _api(settings: dict, method: str, path: str, payload: dict | None = None,
         token: str | None = None, timeout: int = TIMEOUT) -> dict:
    base = (settings.get("paymob_base_url") or "https://accept.paymob.com/api").rstrip("/")
    url = f"{base}/{path.lstrip('/')}"
    data = json.dumps(payload).encode("utf-8") if payload is not None else None
    headers = {"Content-Type": "application/json", "Accept": "application/json"}
    if token:
        headers["Authorization"] = f"Bearer {token}"
    req = urllib.request.Request(url, data=data, headers=headers, method=method)
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            body = resp.read().decode("utf-8")
            return json.loads(body) if body else {}
    except urllib.error.HTTPError as exc:
        detail = exc.read().decode("utf-8", "replace")[:500]
        raise PaymobError(f"Paymob HTTP {exc.code}: {detail}") from exc
    except Exception as exc:  # noqa: BLE001
        raise PaymobError(f"Paymob request failed: {exc}") from exc


def authenticate(settings: dict) -> str:
    api_key = settings.get("paymob_api_key") or ""
    if not api_key:
        raise PaymobError("Paymob API key is not configured")
    result = _api(settings, "POST", "auth/tokens", {"api_key": api_key})
    token = result.get("token")
    if not token:
        raise PaymobError("Paymob auth failed: no token returned")
    return token


def _billing_data(order: dict) -> dict:
    name_parts = (order.get("customer_name") or "Canon Alex Customer").split()
    first = name_parts[0]
    last = " ".join(name_parts[1:]) or "Customer"
    return {
        "first_name": first,
        "last_name": last,
        "phone_number": order.get("phone") or "+201000000000",
        "email": order.get("email") or "orders@canonalex.example",
        "street": order.get("address") or "Smouha",
        "building": "NA",
        "floor": "NA",
        "apartment": "NA",
        "city": order.get("city") or order.get("governorate") or "Alexandria",
        "state": order.get("governorate") or "Alexandria",
        "country": "EG",
        "postal_code": "NA",
    }


def create_payment_key(settings: dict, order: dict) -> dict:
    """Create a Paymob order + payment key and return iframe details.

    Returns ``{iframe_url, paymob_order_id, payment_token, integration_id}``.
    """
    token = authenticate(settings)
    amount_cents = int(order["total_minor"])
    items = [
        {"name": it["name"][:50], "amount": int(it["unit_price_minor"]), "quantity": int(it["qty"]),
         "description": (it.get("slug") or "")[:100]}
        for it in order["items"]
    ] or [{"name": f"Order {order['order_number']}", "amount": amount_cents, "quantity": 1, "description": ""}]
    pm_order = _api(settings, "POST", "ecommerce/orders", {
        "auth_token": token,
        "delivery_needed": order.get("shipping_method") != "pickup",
        "amount_cents": amount_cents,
        "currency": "EGP",
        "merchant_order_id": order["order_number"],
        "items": items,
        "shipping_data": {
            "first_name": (order.get("customer_name") or "").split()[0] if order.get("customer_name") else "NA",
            "last_name": "NA",
            "phone_number": order.get("phone") or "NA",
            "email": order.get("email") or "orders@canonalex.example",
            "street": order.get("address") or "NA",
            "building": "NA",
            "floor": "NA",
            "apartment": "NA",
            "city": order.get("city") or order.get("governorate") or "NA",
            "state": order.get("governorate") or "NA",
            "country": "EG",
            "postal_code": "NA",
            "shipping_method": "PKG",
        },
    }, token=token)
    paymob_order_id = pm_order.get("id")
    if not paymob_order_id:
        raise PaymobError("Paymob order creation failed")

    integration_id = str(settings.get("paymob_integration_id_card") or "")
    if not integration_id:
        raise PaymobError("Paymob card integration id is not configured")
    key_resp = _api(settings, "POST", "acceptance/payment_keys", {
        "auth_token": token,
        "amount_cents": amount_cents,
        "expiration": 3600,
        "order_id": paymob_order_id,
        "billing_data": _billing_data(order),
        "currency": "EGP",
        "integration_id": int(integration_id),
        "lock_order_when_paid": True,
    }, token=token)
    payment_token = key_resp.get("token")
    if not payment_token:
        raise PaymobError("Paymob payment key creation failed")
    iframe_id = settings.get("paymob_iframe_id") or ""
    base = (settings.get("paymob_base_url") or "https://accept.paymob.com/api").rstrip("/")
    iframe_url = f"{base}/acceptance/iframes/{iframe_id}?payment_token={payment_token}"
    return {"iframe_url": iframe_url, "paymob_order_id": str(paymob_order_id),
            "payment_token": payment_token, "integration_id": integration_id}


def create_wallet_payment(settings: dict, order: dict, wallet_phone: str) -> dict:
    """Create a Paymob order + payment key for e-wallets and request the redirect URL."""
    integration_id = str(settings.get("paymob_integration_id_wallet") or "")
    if not integration_id:
        raise PaymobError("Paymob wallet integration id is not configured")
    token = authenticate(settings)
    amount_cents = int(order["total_minor"])
    pm_order = _api(settings, "POST", "ecommerce/orders", {
        "auth_token": token, "delivery_needed": False, "amount_cents": amount_cents,
        "currency": "EGP", "merchant_order_id": order["order_number"],
        "items": [{"name": f"Order {order['order_number']}", "amount": amount_cents, "quantity": 1,
                   "description": ""}],
    }, token=token)
    paymob_order_id = pm_order.get("id")
    if not paymob_order_id:
        raise PaymobError("Paymob order creation failed")
    key_resp = _api(settings, "POST", "acceptance/payment_keys", {
        "auth_token": token, "amount_cents": amount_cents, "expiration": 3600,
        "order_id": paymob_order_id, "billing_data": _billing_data(order), "currency": "EGP",
        "integration_id": int(integration_id),
    }, token=token)
    payment_token = key_resp.get("token")
    if not payment_token:
        raise PaymobError("Paymob payment key creation failed")
    pay_resp = _api(settings, "POST", "acceptance/payments/pay", {
        "source": {"identifier": wallet_phone, "subtype": "WALLET"},
        "payment_token": payment_token,
    }, token=token)
    redirect = pay_resp.get("iframe_redirection_url") or pay_resp.get("redirect_url")
    if not redirect:
        raise PaymobError("Paymob wallet payment did not return a redirect URL")
    return {"redirect_url": redirect, "paymob_order_id": str(paymob_order_id),
            "payment_token": payment_token, "integration_id": integration_id}


def demo_ref(prefix: str = "DEMO") -> str:
    return f"{prefix}-{secrets.token_hex(4).upper()}"
