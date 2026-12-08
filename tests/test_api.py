import json
import os
import tempfile
import unittest
from unittest.mock import patch

import networkx as nx

import server
import udg_bridge
import forbidden_graphs


class ApiHelperTests(unittest.TestCase):
    def test_graph_body_converts_ids_and_edges_to_integers(self):
        self.assertEqual(server._graph_from_body({"nodes": ["1", 2], "edges": [["1", "2"]]}),
                         ([1, 2], [(1, 2)]))

    def test_graph_body_rejects_edges_with_unknown_vertices(self):
        with self.assertRaises(server.ApiError) as raised:
            server._graph_from_body({"nodes": [1], "edges": [[1, 2]]})
        self.assertEqual(raised.exception.status, 400)

    def test_graph_body_rejects_missing_fields(self):
        with self.assertRaises(server.ApiError):
            server._graph_from_body({"nodes": [1]})

    def test_graph_serialize_and_parse_round_trip(self):
        body = {
            "nodes": [{"id": 0, "x": 12.5, "y": 8}, {"id": 1, "x": 30, "y": 9}],
            "edges": [[0, 1]], "unit_length": 75, "next_node": 2,
        }
        saved = server.graph_serialize(body)
        parsed = server.graph_parse({"data": saved})
        self.assertEqual(parsed["nodes"], [0, 1])
        self.assertEqual(parsed["edges"], [[0, 1]])
        self.assertEqual(parsed["positions"], body["nodes"])
        self.assertEqual((parsed["unit_length"], parsed["next_node"]), (75, 2))

    def test_graph_parse_rejects_invalid_file(self):
        with self.assertRaises(server.ApiError) as raised:
            server.graph_parse({"data": {"version": 999}})
        self.assertEqual(raised.exception.status, 400)

    def test_place_endpoint_centers_layout(self):
        result = server.udg_place({
            "layout": [{"id": 3, "x": 0, "y": 0}, {"id": 4, "x": 2, "y": 0}],
            "unit_px": 10, "center": [100, 50],
        })
        points = {p["id"]: (p["x"], p["y"]) for p in result["positions"]}
        self.assertAlmostEqual((points[3][0] + points[4][0]) / 2, 100)
        self.assertAlmostEqual((points[3][1] + points[4][1]) / 2, 50)
        self.assertAlmostEqual(points[4][0] - points[3][0], 20 * udg_bridge.SHRINK)

    def test_forbidden_add_persists_and_detects_duplicate(self):
        with tempfile.TemporaryDirectory() as folder:
            store = forbidden_graphs.ForbiddenStore(os.path.join(folder, "items.json"))
            with patch.object(server, "STORE", store):
                added = server.forbidden_add({"name": "edge", "nodes": [2, 5], "edges": [[2, 5]]})
                duplicate = server.forbidden_add({"name": "same edge", "nodes": [8, 9], "edges": [[9, 8]]})
            self.assertTrue(added["ok"])
            self.assertFalse(duplicate["ok"])
            self.assertEqual(len(forbidden_graphs.ForbiddenStore(store.path).items), 1)

    def test_forbidden_rename_and_remove(self):
        with tempfile.TemporaryDirectory() as folder:
            store = forbidden_graphs.ForbiddenStore(os.path.join(folder, "items.json"))
            store.add("old", [0, 1], [(0, 1)])
            with patch.object(server, "STORE", store):
                renamed = server.forbidden_rename({"name": "new"}, "0")
                self.assertEqual(renamed["items"][0]["name"], "new")
                removed = server.forbidden_remove({}, "0")
            self.assertEqual(removed["items"], [])

    def test_forbidden_check_finds_induced_occurrences(self):
        item = {"name": "P3", "n": 3, "edges": [(0, 1), (1, 2)]}
        with patch.object(server, "STORE", type("Store", (), {"items": [item], "load_error": None})()):
            result = server.forbidden_check({"nodes": [0, 1, 2, 3], "edges": [[0, 1], [1, 2], [2, 3]]})
        self.assertEqual(len(result["matches"]), 2)
        self.assertFalse(result["truncated"])
        self.assertEqual({tuple(m["vertices"]) for m in result["matches"]}, {(0, 1, 2), (1, 2, 3)})

    def test_disconnected_graph_layout_places_components_apart(self):
        with patch.object(udg_bridge, "_run_classifier") as classifier:
            status, points, _ = udg_bridge.make_udg_layout([10, 20], [])
        self.assertEqual(status, "UDG")
        self.assertGreaterEqual(abs(points[10][0] - points[20][0]), 2)
        classifier.assert_not_called()


if __name__ == "__main__":
    unittest.main()

