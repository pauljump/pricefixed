import json
import unittest
from unittest import mock

from pricefixed.adapters import ADAPTERS
from pricefixed.adapters import twotrees
from pricefixed.adapters.twotrees import map_listing, residential_items

RETRIEVED = "2026-12-21T13:30:00+00:00"


def _item(**overrides):
    """A trimmed copy of a real /api/nestio residential row (Mercedes House #1606)."""
    item = {
        "id": 98958,
        "street_address": "550 West 54th Street",
        "unit_number": "1606",
        "bedrooms": 0,
        "bathrooms": 1,
        "price": "4035.00",
        "square_footage": None,
        "date_available": "2027-01-03",
        "status": "Available",
        "listing_type": "For Rent",
        "property_type": "Residential",
        "private": False,
        "layout": "Studio",
        "min_lease_term": 12,
        "max_lease_term": 24,
        "amenities": ["Laundry in Unit", "Dishwasher"],
        "photos": [{"original": "https://assets.nestiostatic.com/unit_photos/originals/a.jpg"}],
        "building": {
            "name": "Mercedes House",
            "street_address": "550 West 54th Street",
            "city": "Manhattan",
            "state": "NY",
            "postal_code": "10019",
            "neighborhood": {"name": "Hell's Kitchen"},
            "location": {"latitude": 40.768, "longitude": -73.991},
        },
    }
    item.update(overrides)
    return item


def _payload(residential, commercial=()):
    return {
        "code": "GET_SUCCESS",
        "status": "success",
        "data": {
            "1": {"id": 1, "label": "residential",
                  "data": json.dumps({"total_items": len(residential), "items": list(residential)})},
            "2": {"id": 2, "label": "commercial",
                  "data": json.dumps({"total_items": len(commercial), "items": list(commercial)})},
        },
    }


class TwoTreesAdapterTest(unittest.TestCase):
    def test_registered(self):
        self.assertIs(ADAPTERS["twotrees"], twotrees.TwoTreesAdapter)

    def test_maps_exact_address_unit_and_provenance(self):
        row = map_listing(_item(), RETRIEVED)
        self.assertEqual(row["source_id"], "twotrees-98958")
        self.assertEqual(row["building_name"], "Mercedes House")
        self.assertEqual(row["address"], "550 West 54th Street")
        self.assertEqual(row["unit_number"], "1606")
        self.assertEqual(row["bedrooms"], 0)
        self.assertEqual(row["bathrooms"], 1.0)
        self.assertEqual(row["price"], 4035.0)
        self.assertEqual(row["available_date"], "2027-01-03")
        self.assertEqual(row["borough"], "Manhattan")
        self.assertEqual(row["zipcode"], "10019")
        self.assertEqual(row["neighborhood"], "Hell's Kitchen")
        self.assertIsNone(row["lease_terms"])
        self.assertEqual(json.loads(row["image_urls"]), ["https://assets.nestiostatic.com/unit_photos/originals/a.jpg"])
        raw = json.loads(row["raw_json"])
        self.assertEqual(raw["_pricefixed_feed_url"], "https://www.twotreesny.com/api/nestio")
        self.assertEqual(raw["_pricefixed_retrieved_at"], RETRIEVED)
        self.assertEqual((raw["min_lease_term"], raw["max_lease_term"]), (12, 24))

    def test_keeps_app_pending_rows_the_site_still_shows(self):
        self.assertIsNotNone(map_listing(_item(status="App Pending"), RETRIEVED))

    def test_keeps_unsyndicated_rows_shown_on_the_official_page(self):
        row = map_listing(_item(private=True), RETRIEVED)
        self.assertIsNotNone(row)
        self.assertTrue(json.loads(row["raw_json"])["private"])

    def test_rejects_rows_that_are_not_exact_current_rentals(self):
        for overrides in (
            {"unit_number": ""},
            {"street_address": "", "building": {"state": "NY"}},
            {"status": "Rented"},
            {"listing_type": "For Sale"},
            {"property_type": "Commercial"},
            {"id": None},
        ):
            with self.subTest(overrides=overrides):
                self.assertIsNone(map_listing(_item(**overrides), RETRIEVED))
        out_of_state = _item()
        out_of_state["building"] = dict(out_of_state["building"], state="NJ")
        self.assertIsNone(map_listing(out_of_state, RETRIEVED))

    def test_reads_only_the_residential_group(self):
        office = _item(id=1, property_type="Commercial", unit_number="Suite 200")
        items = residential_items(_payload([_item()], [office]))
        self.assertEqual([i["id"] for i in items], [98958])

    def test_residential_group_found_by_label_not_key(self):
        payload = _payload([_item()])
        payload["data"] = {"7": payload["data"]["2"], "9": payload["data"]["1"]}
        self.assertEqual(len(residential_items(payload)), 1)
        self.assertEqual(residential_items({"data": {}}), [])

    def test_pull_end_to_end_from_feed_response(self):
        body = json.dumps(_payload([_item(), _item(id=2, status="Rented")]))
        with mock.patch.object(twotrees, "fetch", return_value=body) as fake, \
                mock.patch("builtins.print"):
            rows = twotrees.TwoTreesAdapter().pull()
        fake.assert_called_once_with("https://www.twotreesny.com/api/nestio")
        self.assertEqual([r["source_id"] for r in rows], ["twotrees-98958"])


if __name__ == "__main__":
    unittest.main()
