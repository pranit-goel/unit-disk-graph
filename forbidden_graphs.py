"""
forbidden_graphs.py -- a persistent list of forbidden graphs and induced-subgraph
search. No GUI code here.

Storage: a JSON file (forbidden_graphs.json next to this module by default)
    {"version": 1, "forbidden": [{"name": "claw", "n": 4, "edges": [[0,1],[0,2],[0,3]]}, ...]}
Each forbidden graph is stored with vertices relabelled 0..n-1.

Matching: "G contains H as an induced subgraph" means some vertex subset S of G
has G[S] isomorphic to H (edges AND non-edges must agree). networkx's
GraphMatcher.subgraph_isomorphisms_iter() enumerates exactly these node-induced
embeddings.
"""

import json
import os
import tempfile

import networkx as nx
from networkx.algorithms import isomorphism

DEFAULT_PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)),
                            "forbidden_graphs.json")


# ------------------------------------------------------------------ helpers

def normalize(nodes, edges):
    """Relabel to 0..n-1 (sorted order of the old ids); drop loops and
    duplicates. Returns (n, sorted list of (a, b) with a < b)."""
    order = sorted(nodes)
    index = {v: i for i, v in enumerate(order)}
    pairs = {tuple(sorted((index[u], index[v])))
             for u, v in edges
             if u != v and u in index and v in index}
    return len(order), sorted(pairs)


def to_graph(item):
    g = nx.Graph()
    g.add_nodes_from(range(item["n"]))
    g.add_edges_from(item["edges"])
    return g


# -------------------------------------------------------------------- store

class ForbiddenStore:
    """The saved list. Every change is written to disk immediately."""

    def __init__(self, path=DEFAULT_PATH):
        self.path = path
        self.items = []
        self.load_error = None
        self.load()

    # -- persistence
    def load(self):
        self.items, self.load_error = [], None
        if not os.path.exists(self.path):
            return
        try:
            with open(self.path, "r", encoding="utf-8") as f:
                data = json.load(f)
            items = []
            for d in data["forbidden"]:
                n = int(d["n"])
                if n < 1:
                    raise ValueError("graph with no vertices")
                edges = set()
                for a, b in d["edges"]:
                    a, b = int(a), int(b)
                    if a == b or not (0 <= a < n and 0 <= b < n):
                        raise ValueError("bad edge (%d, %d)" % (a, b))
                    edges.add((min(a, b), max(a, b)))
                items.append({"name": str(d["name"]), "n": n,
                              "edges": sorted(edges)})
            self.items = items
        except Exception as exc:
            # keep the unreadable file instead of overwriting it on the next save
            self.items = []
            backup = self.path + ".corrupt"
            try:
                os.replace(self.path, backup)
                where = "moved to " + backup
            except OSError:
                where = "left in place"
            self.load_error = "Could not read %s (%s: %s); file %s." % (
                self.path, type(exc).__name__, exc, where)

    def save(self):
        folder = os.path.dirname(self.path) or "."
        fd, tmp = tempfile.mkstemp(prefix=".forbidden_", suffix=".tmp", dir=folder)
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as f:
                json.dump({"version": 1,
                           "forbidden": [{"name": it["name"], "n": it["n"],
                                          "edges": [list(e) for e in it["edges"]]}
                                         for it in self.items]},
                          f, indent=1)
            os.replace(tmp, self.path)       # atomic: never leaves a half-written file
        except Exception:
            if os.path.exists(tmp):
                os.remove(tmp)
            raise

    # -- editing
    def add(self, name, nodes, edges):
        """Returns (True, message) or (False, reason)."""
        n, es = normalize(nodes, edges)
        if n == 0:
            return False, "The graph has no vertices."
        new = {"name": (name or "").strip() or "Graph %d" % (len(self.items) + 1),
               "n": n, "edges": es}
        g_new = to_graph(new)
        for it in self.items:
            if it["n"] == n and len(it["edges"]) == len(es) and \
                    nx.is_isomorphic(g_new, to_graph(it)):
                return False, "Already in the list (as '%s')." % it["name"]
        self.items.append(new)
        self.save()
        return True, "Added '%s' (%d vertices, %d edges)." % (new["name"], n, len(es))

    def remove(self, index):
        del self.items[index]
        self.save()

    def rename(self, index, name):
        name = (name or "").strip()
        if name:
            self.items[index]["name"] = name
            self.save()


# ----------------------------------------------------------------- matching

def find_induced(G, H, max_found=500, max_mappings=300000):
    """All vertex sets S of G with G[S] isomorphic to H (each set once).
    Returns (list of frozensets, truncated). 'truncated' is True when a cap was
    hit, i.e. there may be further occurrences."""
    if H.number_of_nodes() == 0 or H.number_of_nodes() > G.number_of_nodes():
        return [], False
    found, seen, tried = [], set(), 0
    for mapping in isomorphism.GraphMatcher(G, H).subgraph_isomorphisms_iter():
        tried += 1
        s = frozenset(mapping)
        if s not in seen:
            seen.add(s)
            found.append(s)
            if len(found) >= max_found:
                return found, True
        if tried >= max_mappings:
            return found, True
    return found, False


def check_all(G, items, **caps):
    """Search G for every forbidden graph in items.
    Returns (matches, truncated_names) where matches is a list of
    {"item": index, "name": str, "vertices": frozenset}."""
    matches, truncated = [], []
    for i, it in enumerate(items):
        sets, cut = find_induced(G, to_graph(it), **caps)
        matches += [{"item": i, "name": it["name"], "vertices": s} for s in sets]
        if cut:
            truncated.append(it["name"])
    return matches, truncated
