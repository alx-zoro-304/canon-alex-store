# -*- coding: utf-8 -*-
"""Shipping carrier adapters (Bosta, Aramex) with safe simulated fallback.

* Bosta: REST API ``POST https://app.bosta.co/api/v2/deliveries?apiVersion=1`` with
  header ``Authorization: <API_KEY>``.
* Aramex: SOAP Shipping API v2 ``CreateShipments`` (needs your Aramex account
  credentials; endpoint/action may need adjustment for your account).
* Egypt Post: no public shipment-creation API is integrated — the store enters the
  number printed by Egypt Post after handing over the parcel (simulated here).
* Pickup from the Smouha branch needs no carrier.

When credentials are missing (or simulation is forced) a local, clearly flagged
placeholder tracking number is generated so the admin & tracking flows work end to end.
"""
from __future__ import annotations

import json
import secrets
import urllib.error
import urllib.request
from datetime import datetime, timedelta, timezone
from xml.sax.saxutils import escape

from . import services

BOSTA_URL = "https://app.bosta.co/api/v2/deliveries?apiVersion=1"
ARAMEX_DEFAULT_URL = "https://ws.aramex.net/ShippingAPI.V2/Shipping/Service_1_0.svc"
TIMEOUT = 25


class ShippingError(Exception):
    pass


def tracking_url(provider: str, tracking: str) -> str:
    if not tracking:
        return ""
    if provider == "bosta":
        return f"https://bosta.co/tracking-shipment/?trackingNumber={tracking}"
    if provider == "aramex":
        return f"https://www.aramex.com/eg/en/track/shipments?ShipmentNumber={tracking}"
    if provider == "egypt_post":
        return "https://www.egyptpost.org/"
    return ""


def _split_name(full_name: str) -> tuple[str, str]:
    parts = (full_name or "").strip().split()
    if not parts:
        return "Canon", "Customer"
    return parts[0], " ".join(parts[1:]) or parts[0]


def _extra_settings(db) -> dict:
    return services.get_settings(db)


def _bosta_create(order: dict, settings: dict) -> dict:
    api_key = (settings.get("bosta_api_key") or "").strip()
    if not api_key:
        raise ShippingError("Bosta API key is not configured")
    first, last = _split_name(order.get("customer_name", ""))
    payload = {
        "type": 10,
        "cod": int(order["total_minor"]) if order.get("payment_method") == "cod" else 0,
        "businessReference": order["order_number"],
        "receiver": {"firstName": first, "lastName": last, "phone": order.get("phone", "")},
        "dropOffAddress": {
            "city": order.get("governorate", ""),
            "zone": order.get("city", "") or order.get("governorate", ""),
            "firstLine": order.get("address", ""),
        },
        "specs": {
            "packageDetails": {
                "itemsCount": max(1, sum(int(i.get("qty", 1)) for i in order.get("items", []))),
                "description": "Canon Alex order " + order["order_number"],
                "weight": 1,
            }
        },
    }
    req = urllib.request.Request(
        BOSTA_URL, data=json.dumps(payload).encode("utf-8"), method="POST",
        headers={"Authorization": api_key, "Content-Type": "application/json", "Accept": "application/json"},
    )
    try:
        with urllib.request.urlopen(req, timeout=TIMEOUT) as resp:
            data = json.loads(resp.read().decode("utf-8") or "{}")
    except urllib.error.HTTPError as exc:
        raise ShippingError(f"Bosta HTTP {exc.code}: {exc.read().decode('utf-8', 'replace')[:300]}") from exc
    except Exception as exc:  # noqa: BLE001
        raise ShippingError(f"Bosta request failed: {exc}") from exc
    body = data.get("data") if isinstance(data, dict) else {}
    body = body if isinstance(body, dict) else {}
    tracking = body.get("trackingNumber") or data.get("trackingNumber")
    shipment_id = body.get("_id") or body.get("id") or ""
    if not tracking:
        raise ShippingError("Bosta did not return a tracking number")
    return {"tracking_number": str(tracking), "shipment_id": str(shipment_id)}


def _aramex_create(order: dict, settings: dict) -> dict:
    username = (settings.get("aramex_username") or "").strip()
    password = (settings.get("aramex_password") or "").strip()
    account = (settings.get("aramex_account_number") or "").strip()
    if not (username and password and account):
        raise ShippingError("Aramex credentials are not configured")
    first, last = _split_name(order.get("customer_name", ""))
    now = datetime.now(timezone.utc)
    ship_date = now.strftime("%Y-%m-%dT%H:%M:%S")
    due_date = (now + timedelta(days=3)).strftime("%Y-%m-%dT00:00:00")
    account_entity = settings.get("aramex_account_entity") or "EGY"
    account_pin = settings.get("aramex_account_pin") or ""
    account_country = settings.get("aramex_account_country_code") or "EG"

    def tag(name: str, value: object) -> str:
        return f"<{name}>{escape(str(value))}</{name}>"

    party = (
        "<Party>"
        + tag("Account", account) + tag("AccountEntity", account_entity)
        + tag("AccountPin", account_pin) + tag("AccountCountryCode", account_country)
        + tag("PartyAddress",
              "<Line1>" + escape(order.get("address", "")) + "</Line1>"
              + "<City>" + escape(order.get("city", "") or order.get("governorate", "")) + "</City>"
              + "<CountryCode>EG</CountryCode></PartyAddress>")
        + tag("Contact",
              "<PersonName>" + escape(order.get("customer_name", "")) + "</PersonName>"
              + "<CompanyName>Canon Alex</CompanyName>"
              + "<PhoneNumber1>" + escape(order.get("phone", "")) + "</PhoneNumber1>"
              + "<CellPhone>" + escape(order.get("phone", "")) + "</CellPhone>"
              + "<EmailAddress>" + escape(order.get("email") or "orders@canonalex.example") + "</EmailAddress>")
        + "</Party>"
    )
    shipment = (
        "<Shipment>"
        + "<Shipper>" + party + "</Shipper>"
        + "<Consignee>" + party + "</Consignee>"
        + tag("ShippingDateTime", ship_date) + tag("DueDate", due_date)
        + tag("Comments", f"Canon Alex order {order['order_number']}")
        + tag("Reference1", order["order_number"])
        + "<Details>"
        + tag("ActualWeight", "<Value>1</Value><Unit>KG</Unit>")
        + "<Dimensions><Length>30</Length><Width>25</Width><Height>20</Height><Unit>CM</Unit></Dimensions>"
        + tag("ProductGroup", "DOM") + tag("ProductType", "OND")
        + tag("PaymentType", "3" if order.get("payment_method") == "cod" else "P")
        + tag("Services", "")
        + "</Details>"
        + "<PickupAddress>" + party + "</PickupAddress>"
        + "</Shipment>"
    )
    envelope = (
        '<?xml version="1.0" encoding="utf-8"?>'
        '<soapenv:Envelope xmlns:soapenv="http://schemas.xmlsoap.org/soap/envelope/" '
        'xmlns:ship="http://ws.aramex.net/ShippingAPI.V2/Shipping/Service_1_0">'
        "<soapenv:Header/><soapenv:Body><ship:CreateShipments>"
        "<ship:ClientInfo>"
        + tag("UserName", username) + tag("Password", password) + tag("Version", "v1.0")
        + tag("AccountNumber", account) + tag("AccountPin", account_pin)
        + tag("AccountEntity", account_entity) + tag("AccountCountryCode", account_country)
        + tag("SourceApplication", "CanonAlexWeb")
        + "</ship:ClientInfo>"
        "<ship:Shipments>" + shipment + "</ship:Shipments>"
        "</ship:CreateShipments></soapenv:Body></soapenv:Envelope>"
    )
    url = (settings.get("aramex_base_url") or ARAMEX_DEFAULT_URL).strip()
    req = urllib.request.Request(
        url, data=envelope.encode("utf-8"), method="POST",
        headers={"Content-Type": "text/xml; charset=utf-8",
                 "SOAPAction": "http://ws.aramex.net/ShippingAPI.V2/Shipping/IService_1_0/CreateShipments"},
    )
    try:
        with urllib.request.urlopen(req, timeout=TIMEOUT) as resp:
            xml = resp.read().decode("utf-8", "replace")
    except urllib.error.HTTPError as exc:
        raise ShippingError(f"Aramex HTTP {exc.code}: {exc.read().decode('utf-8', 'replace')[:300]}") from exc
    except Exception as exc:  # noqa: BLE001
        raise ShippingError(f"Aramex request failed: {exc}") from exc
    import re
    numbers = re.findall(r"<(?:\w+:)?ShipmentNumber>([^<]+)</(?:\w+:)?ShipmentNumber>", xml)
    ids = re.findall(r"<(?:\w+:)?ID>([^<]+)</(?:\w+:)?ID>", xml)
    if not numbers:
        has_errors = re.findall(r"<(?:\w+:)?HasErrors>([^<]+)</(?:\w+:)?HasErrors>", xml)
        raise ShippingError("Aramex did not return a shipment number"
                            + (f" (HasErrors={has_errors[0]})" if has_errors else ""))
    return {"tracking_number": numbers[0].strip(), "shipment_id": (ids[0].strip() if ids else "")}


def simulated_tracking(provider: str) -> str:
    digits = "".join(secrets.choice("0123456789") for _ in range(9))
    prefix = {"bosta": "BST", "aramex": "ARX", "egypt_post": "EP", "pickup": "PKP"}.get(provider, "SHP")
    return f"{prefix}{digits}"


def create_shipment(db, order: dict, force_simulate: bool = False,
                    provider: str | None = None) -> dict:
    """Create a shipment for an order. Returns a result dict (never raises for API issues)."""
    settings = _extra_settings(db)
    prov = provider or order.get("shipping_provider") or "aramex"
    if prov == "pickup":
        code = "PKP-" + "".join(c for c in order["order_number"] if c.isalnum())[-6:]
        return {"ok": True, "simulated": True, "provider": "pickup", "carrier": "استلام من الفرع",
                "tracking_number": code, "shipment_id": "", "tracking_url": "",
                "message": "جهّز الطلب للاستلام من فرع سموحة. كود الاستلام: " + code}
    if prov not in ("bosta", "aramex", "egypt_post"):
        return {"ok": False, "error": "شركة الشحن غير معروفة"}

    use_real = (not force_simulate) and (
        (prov == "bosta" and settings.get("bosta_enabled") == "1" and settings.get("bosta_api_key"))
        or (prov == "aramex" and settings.get("aramex_enabled") == "1"
            and settings.get("aramex_username") and settings.get("aramex_account_number"))
    )
    if not use_real:
        tracking = simulated_tracking(prov)
        label = services.CARRIERS[prov]["label"]
        note = ("رقم تتبع تجريبي (وضع المحاكاة)" if prov in ("bosta", "aramex")
                else "رقم تتبع مبدئي — أدخل رقم الشحنة الفعلي من البريد المصري بعد التسليم")
        return {"ok": True, "simulated": True, "provider": prov, "carrier": label,
                "tracking_number": tracking, "shipment_id": "",
                "tracking_url": tracking_url(prov, tracking), "message": note}
    try:
        if prov == "bosta":
            res = _bosta_create(order, settings)
        else:
            res = _aramex_create(order, settings)
        return {"ok": True, "simulated": False, "provider": prov,
                "carrier": services.CARRIERS[prov]["label"],
                "tracking_number": res["tracking_number"], "shipment_id": res.get("shipment_id", ""),
                "tracking_url": tracking_url(prov, res["tracking_number"]),
                "message": "تم إنشاء الشحنة لدى " + services.CARRIERS[prov]["label"]}
    except ShippingError as exc:
        return {"ok": False, "error": str(exc)}
