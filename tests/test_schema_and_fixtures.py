"""Static checks: the output schema stays strict-compatible, fixtures stay consistent with it and with the DB."""
import json
import re
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SCHEMA = json.loads((ROOT / "schemas" / "meal_extraction.v1.json").read_text(encoding="utf-8"))
FIXTURES = [
    json.loads(line)
    for line in (ROOT / "tests" / "fixtures" / "messages.v1.jsonl").read_text(encoding="utf-8").splitlines()
    if line.strip()
]
MIGRATION = (ROOT / "db" / "migrations" / "001_init.sql").read_text(encoding="utf-8")
MEAL_TYPES = {"sniadanie", "drugie_sniadanie", "obiad", "podwieczorek", "kolacja", "przekaska", "napoj"}
# Keywords the API rejects or ignores in structured-output schemas.
UNSUPPORTED = {"minimum", "maximum", "exclusiveMinimum", "exclusiveMaximum", "multipleOf",
               "minLength", "maxLength", "nullable", "pattern", "minItems", "maxItems"}


def walk_objects(node, path="$"):
    if isinstance(node, dict):
        if node.get("type") == "object":
            yield path, node
        for k, v in node.items():
            yield from walk_objects(v, f"{path}.{k}")
    elif isinstance(node, list):
        for i, v in enumerate(node):
            yield from walk_objects(v, f"{path}[{i}]")


def all_keys(node):
    if isinstance(node, dict):
        for k, v in node.items():
            yield k
            if k != "properties":  # property names are data, not keywords
                yield from all_keys(v)
            else:
                for sub in v.values():
                    yield from all_keys(sub)
    elif isinstance(node, list):
        for v in node:
            yield from all_keys(v)


def sql_check_values(constraint_name):
    match = re.search(rf"CONSTRAINT {constraint_name} CHECK \(\w+ IN \(([^)]*)\)\)", MIGRATION)
    assert match, constraint_name
    return set(re.findall(r"'([^']+)'", match.group(1)))


class SchemaTests(unittest.TestCase):
    def test_every_object_is_closed_and_fully_required(self):
        for path, obj in walk_objects(SCHEMA):
            with self.subTest(path=path):
                self.assertIs(obj.get("additionalProperties"), False)
                self.assertEqual(set(obj.get("required", [])), set(obj.get("properties", {})))

    def test_no_unsupported_keywords(self):
        self.assertEqual(set(all_keys(SCHEMA)) & UNSUPPORTED, set())

    def test_enums_match_database(self):
        props, item = SCHEMA["properties"], SCHEMA["properties"]["items"]["items"]["properties"]
        self.assertEqual(set(props["place"]["enum"]), sql_check_values("ck_meals_place"))
        self.assertEqual(set(props["macros_basis"]["enum"]), sql_check_values("ck_meals_basis"))
        self.assertEqual(set(props["confidence"]["enum"]), sql_check_values("ck_meals_conf"))
        self.assertEqual(set(props["meal_type_stated"]["anyOf"][0]["enum"]), sql_check_values("ck_meals_type"))
        self.assertEqual(set(item["category"]["enum"]), sql_check_values("ck_items_cat"))
        self.assertEqual(set(item["weight_state"]["enum"]), sql_check_values("ck_items_wstate"))


class FixtureTests(unittest.TestCase):
    def test_fixture_ids_unique(self):
        ids = [f["id"] for f in FIXTURES]
        self.assertEqual(len(ids), len(set(ids)))

    def test_fixture_values_are_valid(self):
        place = set(SCHEMA["properties"]["place"]["enum"])
        for f in FIXTURES:
            with self.subTest(id=f["id"]):
                self.assertTrue(f["messages"])
                e = f["expect"]
                if "meal_type" in e:
                    self.assertIn(e["meal_type"], MEAL_TYPES)
                if "place" in e:
                    self.assertIn(e["place"], place)
                for n in e.get("nova_meal_in", []):
                    self.assertIn(n, (1, 2, 3, 4))
                if e.get("eaten_at_stated"):
                    self.assertRegex(e["eaten_at_stated"], r"^([01]\d|2[0-3]):[0-5]\d$")


if __name__ == "__main__":
    unittest.main()
