"""Two Trees Management — public residential availability from the official site.

The official availability page (https://www.twotreesny.com/availabilities/apartments)
is a client-rendered app. Its bundle loads ``/api/nestio`` on the same host, which
returns Two Trees' Nestio inventory grouped by label: ``residential`` and
``commercial``. Each group's ``data`` is a JSON *string* holding
``{"total_items": N, "items": [...]}``. Residential items carry the manager's unit
label, the building's exact street address, rent, beds/baths, availability date
and a min/max lease term.

Nestio's ``private`` flag is not a filter here: rows marked private (not
syndicated to other listing sites) are still shown on Two Trees' own public
availability page, so they are kept, with the flag preserved in ``raw_json``.

This is current-vacancy evidence only. It is not a roster of the portfolio, and
commercial (office/retail) rows are never collected.
"""
import json
from datetime import datetime, timezone

from ..core import SourceAdapter, fetch


SITE_URL = "https://www.twotreesny.com/availabilities/apartments"
API_URL = "https://www.twotreesny.com/api/nestio"

# Statuses the official page shows as current inventory. Anything else
# (rented, off market, ...) is dropped so stale rows cannot leak in.
ACTIVE_STATUSES = {"available", "app pending"}


def _date(value):
    value = str(value or "").strip()
    return value[:10] if value else None


def _number(value, cast=float):
    if value in (None, ""):
        return None
    try:
        return cast(value)
    except (TypeError, ValueError):
        return None


def residential_items(payload):
    """Return the residential item list from the ``/api/nestio`` response.

    Groups are matched by their ``label``, not their numeric key, so a reordering
    on the site cannot silently pull commercial inventory.
    """
    groups = (payload or {}).get("data") or {}
    if isinstance(groups, list):
        groups = {str(i): g for i, g in enumerate(groups)}
    for group in groups.values():
        if str((group or {}).get("label") or "").lower() != "residential":
            continue
        inner = group.get("data")
        if isinstance(inner, str):
            inner = json.loads(inner) if inner.strip() else {}
        return list((inner or {}).get("items") or [])
    return []


def map_listing(item, retrieved_at):
    """Map one Nestio item, or return None when it is not exact-address rental evidence."""
    building = item.get("building") or {}
    community = building.get("community") or {}
    address = str(item.get("street_address") or building.get("street_address") or "").strip()
    unit_number = str(item.get("unit_number") or "").strip()
    state = str(building.get("state") or community.get("state") or "").upper()
    if (
        item.get("id") is None
        or not address
        or not unit_number
        or state != "NY"
        or str(item.get("listing_type") or "").lower() != "for rent"
        or str(item.get("property_type") or "").lower() != "residential"
        or str(item.get("status") or "").lower() not in ACTIVE_STATUSES
    ):
        return None

    location = building.get("location") or {}
    photos = [p["original"] for p in item.get("photos") or [] if p.get("original")]
    raw = dict(item)
    raw["_pricefixed_source_url"] = SITE_URL
    raw["_pricefixed_feed_url"] = API_URL
    raw["_pricefixed_retrieved_at"] = retrieved_at
    return {
        "source_id": f"twotrees-{item['id']}",
        "building_name": str(building.get("name") or community.get("name") or "").strip() or None,
        "address": address,
        "unit_number": unit_number,
        "bedrooms": _number(item.get("bedrooms"), int),
        "bathrooms": _number(item.get("bathrooms")),
        "price": _number(item.get("price")),
        "sqft": _number(item.get("square_footage"), int),
        "available_date": _date(item.get("date_available")),
        # The feed gives one asking price plus a min/max lease term, not a price
        # per term, so lease_terms stays empty; the term range is kept in raw_json.
        "lease_terms": None,
        "amenities": json.dumps(item["amenities"]) if item.get("amenities") else None,
        "description": item.get("description"),
        "floor_plan_url": None,
        "image_urls": json.dumps(photos) if photos else None,
        "latitude": location.get("latitude"),
        "longitude": location.get("longitude"),
        "neighborhood": (building.get("neighborhood") or {}).get("name"),
        "borough": building.get("city") or community.get("city"),
        "zipcode": building.get("postal_code") or community.get("postal_code"),
        "is_flex": 0,
        "is_rent_stabilized": 0,
        "finish_level": None,
        "raw_json": json.dumps(raw, default=str),
    }


class TwoTreesAdapter(SourceAdapter):
    name = "twotrees"
    description = "Two Trees Management — official site's public Nestio residential availability feed"

    def pull(self):
        retrieved_at = datetime.now(timezone.utc).replace(microsecond=0).isoformat()
        items = residential_items(json.loads(fetch(API_URL)))
        rows = [row for item in items if (row := map_listing(item, retrieved_at))]
        print(f"  Two Trees: {len(rows)} of {len(items)} residential items accepted")
        return rows
