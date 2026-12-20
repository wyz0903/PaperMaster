import tempfile
import unittest

from papermaster.library import Library


class DiscoveryTests(unittest.TestCase):
    def setUp(self):
        work = tempfile.TemporaryDirectory()
        self.addCleanup(work.cleanup)
        self.library = library = Library(work.name)
        library.add({"id": "A", "title": "Robot teleoperation", "abstract": "通信延迟下的接触力控制"})
        library.add({"id": "B", "title": "Transport latency in packet routing"}, ["Queueing"])
        library.add({"id": "C", "title": "Satellite routing"}, ["Satellite scheduling"])
        library.add({"id": "D", "title": "Microsurgery"}, ["Surgical systems", "Haptic feedback"])
        library.add({"id": "E", "title": "Unrelated study"}, ["Thermal data"])
        library.add({"id": "F", "title": "Finance"}, [], [{"author": "Test", "summary": "Delayed feedback"}])
        library.add({"id": "G", "title": "Communication delay"})
        library.trash("G", "Retired")

    def test_cross_language_and_source(self):
        self.assertFalse(self.library.search("通信延迟 机器人")["results"])
        hits = {r["id"]: r for r in self.library.discover("通信延迟 机器人")["results"]}
        self.assertIn("latency", hits["B"]["terms"])
        self.assertEqual(hits["F"]["analysis_author"], "Test")
        self.assertEqual(hits["C"]["via"]["id"], "B")
        self.assertEqual(hits["C"]["via"]["to"], "routing")
        self.assertEqual(hits["D"]["via"]["id"], "A")
        self.assertFalse({"E", "G"} & hits.keys())

    def test_seed_and_filters(self):
        hits = self.library.discover(seed="A", without_analysis=True)["results"]
        self.assertEqual(hits, self.library.discover(seed="A", without_analysis=True)["results"])
        rows = {r["id"]: r for r in hits}
        self.assertEqual(rows["D"]["evidence_id"], "D:page:2")
        self.assertTrue({"A", "E", "F", "G"}.isdisjoint(rows))
        self.assertEqual(len(self.library.discover("时滞", limit=1)["results"]), 1)
        self.library.trash("B", "Retired")
        self.assertNotIn("C", [r["id"] for r in self.library.discover("时滞")["results"]])

    def test_bridges_are_visible_among_many_literal_hits(self):
        for i in range(12):
            self.library.add({"id": f"X{i}", "title": "Latency and feedback control"})
        lead = self.library.discover("packet latency", limit=5)["results"]
        self.assertEqual(lead[4]["via"]["title"], "Transport latency in packet routing")
        self.assertEqual(lead[4]["id"], "C")

    def test_seed_ignores_unique_identifiers(self):
        codes = " ".join(f"experiment{i}" for i in range(50))
        self.library.add({"id": "S", "title": codes, "abstract": "temporal alignment"})
        self.library.add({"id": "T", "title": "多传感器融合"})
        self.assertEqual(self.library.discover(seed="S")["results"][0]["id"], "T")

    def test_session_observes_external_writes(self):
        with self.library.session():
            self.library.discover("时滞")
            Library(self.library.root).trash("B", "Retired")
            self.assertNotIn("B", [r["id"] for r in self.library.discover("时滞")["results"]])

    def test_no_evidence_or_invalid_input(self):
        self.assertEqual(self.library.discover("research method")["results"], [])
        for options in [{}, {"seed": "G"}, {"query": "a" * 501}, {"query": "latency", "limit": 0}]:
            with self.assertRaises(ValueError):
                self.library.discover(**options)
