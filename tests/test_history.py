import tempfile, unittest
from pathlib import Path
from unittest import mock

from smap import history


class HistoryTest(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.patches = [mock.patch.object(history, "SNAP", self.tmp / "snapshots"),
                        mock.patch.object(history, "PRED", self.tmp / "predictions"),
                        mock.patch.object(history, "MOVES", self.tmp / "moves.csv")]
        for p in self.patches:
            p.start()

    def tearDown(self):
        for p in self.patches:
            p.stop()

    def test_snapshot_roundtrip_and_diff(self):
        history.write_snapshot("2026-01-01", {1: {"netflix"}, 2: {"prime", "filmin"}})
        history.write_snapshot("2026-01-08", {1: {"hbomax"}, 2: {"prime", "filmin"}, 3: {"mubi"}})
        a = history.read_snapshot("2026-01-01")
        b = history.read_snapshot("2026-01-08")
        self.assertEqual(history.snapshot_dates(), ["2026-01-01", "2026-01-08"])
        arr, dep = history.diff(a, b)
        self.assertEqual(arr, [(1, "hbomax"), (3, "mubi")])
        self.assertEqual(dep, [(1, "netflix")])

    def test_moves_are_not_duplicated(self):
        history.append_moves("2026-01-08", [(1, "hbomax")], [(1, "netflix")])
        history.append_moves("2026-01-08", [(1, "hbomax")], [(1, "netflix")])
        self.assertEqual(len(history.read_moves()), 2)

    def test_score_uses_prediction_made_before_the_move(self):
        history.write_predictions("2026-01-01", [
            {"id": 1, "status": "licensed", "next": "hbomax", "conf": "medium"},
            {"id": 2, "status": "licensed", "next": "skyshowtime", "conf": "low"},
            {"id": 3, "status": "home", "next": "disney", "conf": "high"},
        ])
        moves = [
            {"date": "2026-01-08", "id": 1, "platform": "hbomax", "change": "arrived"},
            {"date": "2026-01-08", "id": 2, "platform": "netflix", "change": "arrived"},
            {"date": "2026-01-08", "id": 3, "platform": "prime", "change": "arrived"},  # not licensed: not scored
            {"date": "2026-01-08", "id": 1, "platform": "netflix", "change": "left"},
        ]
        s = history.score(moves)
        self.assertEqual((s["scored"], s["hits"], s["arrivals"], s["departures"]), (2, 1, 3, 1))
        self.assertEqual(s["by_conf"]["medium"], {"scored": 1, "hits": 1})
        self.assertEqual(s["by_conf"]["low"], {"scored": 1, "hits": 0})


if __name__ == "__main__":
    unittest.main()
