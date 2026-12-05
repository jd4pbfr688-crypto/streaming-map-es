import json, unittest

from smap.config import COUNTRIES, ROOT


class CountriesTest(unittest.TestCase):
    def test_each_country_rules_point_at_its_own_services(self):
        for c, conf in COUNTRIES.items():
            owners = json.loads((ROOT / "rules" / f"owners{'' if c == 'es' else '-' + c}.json").read_text())
            for g in owners["groups"]:
                if g["home"]:
                    self.assertIn(g["home"], conf["platforms"], f"{c}: {g['key']}")

    def test_provider_ids_are_not_shared_between_services(self):
        for c, conf in COUNTRIES.items():
            ids = [p for _, pids in conf["platforms"].values() for p in pids]
            self.assertEqual(len(ids), len(set(ids)), c)
