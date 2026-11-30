import gzip
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

import igraph as ig
import jgf

APP = Path(__file__).resolve().parents[1] / "main.py"


def invoke(graphs, **options):
    with tempfile.TemporaryDirectory() as temp:
        root = Path(temp)
        jgf.igraph.save(graphs, str(root / "network.json.gz"), compressed=True)
        (root / "config.json").write_text(json.dumps(dict(network="network.json.gz", **options)))
        result = subprocess.run([sys.executable, str(APP), "config.json"], cwd=temp,
                                text=True, capture_output=True)
        output = root / "output" / "network.json.gz"
        if not output.exists():
            return result, []
        # Undefined metrics must not emit nonstandard JSON tokens.
        def invalid(token):
            raise AssertionError("Invalid JSON token: " + token)
        with gzip.open(output, "rt") as stream:
            json.load(stream, parse_constant=invalid)
        return result, jgf.igraph.load(str(output), compressed=True)


class TestApp(unittest.TestCase):
    def runApp(self, graphs, **options):
        result, output = invoke(graphs, **options)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        return output

    def test_strict_percentile_ranks_only_eligible_edges(self):
        graph = ig.Graph(n=5, edges=[(0, 1), (0, 2), (0, 3), (0, 4)])
        graph.es["weight"] = [0.8, 0.1, 0.5, 0.9]
        result, = self.runApp(graph, threshold=0.2, percentile=0.7, **{
            "strict-percentile": True, "retain-weights": True,
        })
        self.assertEqual(result.get_edgelist(), [(0, 1), (0, 4)])
        self.assertEqual(result.es["weight"], [0.8, 0.9])

    def test_strict_ties_use_input_order_and_quantile_keeps_ties(self):
        graph = ig.Graph(n=5, edges=[(0, 1), (0, 2), (0, 3), (0, 4)])
        graph.es["weight"] = [1, 1, 1, 0.2]
        strict, = self.runApp(graph, percentile=0.25, **{"strict-percentile": True})
        nonstrict, = self.runApp(graph, percentile=0.25)
        self.assertEqual(strict.get_edgelist(), [(0, 1)])
        self.assertEqual(nonstrict.ecount(), 3)

    def test_percentile_endpoints_preserve_graph_and_nodes(self):
        graph = ig.Graph(n=3, edges=[(0, 1), (1, 2)], directed=True)
        graph.es["weight"] = [-0.3, 0.5]
        empty, = self.runApp(graph, percentile=0)
        same, = self.runApp(graph, percentile=1, **{"retain-weights": True})
        self.assertEqual(empty.ecount(), 0)
        self.assertEqual(empty.vcount(), 3)
        self.assertTrue(empty.is_directed())
        self.assertEqual(same.es["weight"], [-0.3, 0.5])

    def test_layered_filter_uses_absolute_selection_by_default(self):
        graph = ig.Graph(n=3, edges=[(0, 1), (1, 2)])
        graph.es["weight"] = [-0.7, 0.3]
        result, = self.runApp(graph, threshold=0.5, transform="layered",
                              **{"retain-weights": True})
        self.assertEqual(result.es["weight"], [0.7])
        self.assertEqual(result.es["layer"], ["negative"])
        self.assertEqual(result["edge-layer-weights"]["negative"], -1)

    def test_invalid_percentile_fails_with_actionable_message(self):
        graph = ig.Graph(n=2, edges=[(0, 1)])
        graph.es["weight"] = [1]
        proc, output = invoke(graph, percentile=20)
        self.assertNotEqual(proc.returncode, 0)
        self.assertIn("percentile must be a fraction between 0 and 1", proc.stderr)
        self.assertFalse(output)
