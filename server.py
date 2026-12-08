"""
server.py -- a minimal JSON API so a browser can use the existing Python code.

Nothing mathematical lives here: every endpoint is a thin wrapper around a
function that already exists in udg_bridge.py, forbidden_graphs.py or
graph_editor.py. Only the standard library is used (plus networkx, which the
project already needs).

Run:   python server.py            (listens on 127.0.0.1:8000)
Env:   UDG_HOST, UDG_PORT          bind address / port
       UDG_ALLOWED_ORIGIN          value of Access-Control-Allow-Origin
                                   (default "*"; set it to the deployed
                                   frontend URL in production)

Endpoints (all JSON)
--------------------
GET    /api/health
GET    /api/config                      GraphEditor constants (UDG_*, RANDOM_*, DISK_*)
POST   /api/udg/make                    udg_bridge.make_udg_layout
POST   /api/udg/place                   udg_bridge.place_centered
GET    /api/forbidden                   ForbiddenStore.items (+ load_error)
POST   /api/forbidden                   ForbiddenStore.add
PATCH  /api/forbidden/<index>           ForbiddenStore.rename
DELETE /api/forbidden/<index>           ForbiddenStore.remove
POST   /api/forbidden/check             forbidden_graphs.check_all
POST   /api/graph/serialize             graph_editor.graph_to_dict
POST   /api/graph/parse                 graph_editor.graph_from_dict
"""

import json
import os
import re
import sys
import threading
import types
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import networkx as nx

import udg_bridge
import forbidden_graphs


def _import_graph_editor():
    """graph_editor.py imports tkinter at module level. Its helpers
    (graph_to_dict, graph_from_dict) and the GraphEditor constants do not need
    a display, so if tkinter is not installed (typical on servers) a stand-in
    module is registered just for the import. The file itself is untouched."""
    try:
        import tkinter  # noqa: F401
    except ImportError:
        stub = types.ModuleType("tkinter")
        for name in ("ttk", "filedialog", "messagebox", "simpledialog"):
            sub = types.ModuleType("tkinter." + name)
            setattr(stub, name, sub)
            sys.modules["tkinter." + name] = sub
        sys.modules["tkinter"] = stub
    import graph_editor
    return graph_editor


graph_editor = _import_graph_editor()
Editor = graph_editor.GraphEditor

STORE = forbidden_graphs.ForbiddenStore()
STORE_LOCK = threading.Lock()


class ApiError(Exception):
    def __init__(self, status, message):
        super().__init__(message)
        self.status = status
        self.message = message


# ------------------------------------------------------------------ helpers

def _graph_from_body(body):
    """{"nodes": [ids], "edges": [[u, v], ...]} -> (nodes, edges) as ints."""
    try:
        nodes = [int(v) for v in body["nodes"]]
        edges = [(int(u), int(v)) for u, v in body["edges"]]
    except (KeyError, TypeError, ValueError):
        raise ApiError(400, "expected {nodes: [int], edges: [[int, int]]}")
    known = set(nodes)
    for u, v in edges:
        if u not in known or v not in known:
            raise ApiError(400, "edge (%d, %d) uses an unknown vertex" % (u, v))
    return nodes, edges


def _nx_graph(nodes, edges):
    G = nx.Graph()
    G.add_nodes_from(nodes)
    G.add_edges_from(edges)
    return G


def _positions_out(positions):
    return [{"id": v, "x": p[0], "y": p[1]} for v, p in positions.items()]


def _positions_in(items):
    try:
        return {int(it["id"]): (float(it["x"]), float(it["y"])) for it in items}
    except (KeyError, TypeError, ValueError):
        raise ApiError(400, "expected [{id, x, y}, ...]")


def _store_payload():
    return {"items": STORE.items, "load_error": STORE.load_error}


# ---------------------------------------------------------------- endpoints

def get_config(_body):
    return {
        "UDG_INITIAL_K": Editor.UDG_INITIAL_K,
        "UDG_LEVELS": Editor.UDG_LEVELS,
        "UDG_TIME_LIMIT": Editor.UDG_TIME_LIMIT,
        "RANDOM_EDGE_PROB": Editor.RANDOM_EDGE_PROB,
        "RANDOM_MAX_VERTICES": Editor.RANDOM_MAX_VERTICES,
        "DISK_RADIUS_FACTOR": Editor.DISK_RADIUS_FACTOR,
        "DISK_RGB": list(Editor.DISK_RGB),
        "DISK_ALPHA": Editor.DISK_ALPHA,
        "DISK_OUTLINE": Editor.DISK_OUTLINE,
    }


def udg_make(body):
    nodes, edges = _graph_from_body(body)
    try:
        status, positions, message = udg_bridge.make_udg_layout(
            nodes, edges,
            initial_k=Editor.UDG_INITIAL_K,
            levels=Editor.UDG_LEVELS,
            time_limit=Editor.UDG_TIME_LIMIT)
    except Exception as exc:          # same handling as the editor's worker thread
        status, positions, message = "ERROR", None, "%s: %s" % (type(exc).__name__, exc)
    return {"status": status, "message": message,
            "positions": _positions_out(positions) if positions else None}


def udg_place(body):
    layout = _positions_in(body.get("layout") or [])
    if not layout:
        raise ApiError(400, "layout is empty")
    try:
        unit_px = float(body["unit_px"])
        center = tuple(float(c) for c in body.get("center", (0.0, 0.0)))
    except (KeyError, TypeError, ValueError):
        raise ApiError(400, "expected unit_px and optional center [x, y]")
    return {"positions": _positions_out(
        udg_bridge.place_centered(layout, unit_px, center))}


def forbidden_list(_body):
    with STORE_LOCK:
        return _store_payload()


def forbidden_add(body):
    nodes, edges = _graph_from_body(body)
    with STORE_LOCK:
        try:
            ok, message = STORE.add(body.get("name"), nodes, edges)
        except OSError as exc:
            raise ApiError(500, "Could not save: %s" % exc)
        return dict(_store_payload(), ok=ok, message=message)


def _index(raw):
    index = int(raw)
    if not 0 <= index < len(STORE.items):
        raise ApiError(404, "no forbidden graph at index %d" % index)
    return index


def forbidden_rename(body, raw_index):
    with STORE_LOCK:
        index = _index(raw_index)
        try:
            STORE.rename(index, body.get("name"))
        except OSError as exc:
            raise ApiError(500, "Could not save: %s" % exc)
        return _store_payload()


def forbidden_remove(_body, raw_index):
    with STORE_LOCK:
        index = _index(raw_index)
        try:
            STORE.remove(index)
        except OSError as exc:
            raise ApiError(500, "Could not save: %s" % exc)
        return _store_payload()


def forbidden_check(body):
    nodes, edges = _graph_from_body(body)
    supplied_items = body.get("items")
    if supplied_items is None:
        with STORE_LOCK:
            items = [dict(item) for item in STORE.items]
    else:
        if not isinstance(supplied_items, list):
            raise ApiError(400, "items must be a list of forbidden graphs")
        items = []
        try:
            for item in supplied_items:
                n = int(item["n"])
                if n < 1:
                    raise ValueError("graph with no vertices")
                graph_edges = sorted({(min(int(u), int(v)), max(int(u), int(v)))
                                      for u, v in item["edges"]})
                if any(u == v or u < 0 or v >= n for u, v in graph_edges):
                    raise ValueError("bad edge")
                items.append({"name": str(item["name"]), "n": n,
                              "edges": graph_edges})
        except (KeyError, TypeError, ValueError) as exc:
            raise ApiError(400, "invalid forbidden graph list: %s" % exc)
    matches, truncated = forbidden_graphs.check_all(_nx_graph(nodes, edges), items)
    return {"matches": [{"item": m["item"], "name": m["name"],
                         "vertices": sorted(m["vertices"])} for m in matches],
            "truncated": truncated}


def graph_serialize(body):
    positions = _positions_in(body.get("nodes") or [])
    edges = [(int(u), int(v)) for u, v in body.get("edges") or []]
    G = _nx_graph(list(positions), edges)
    return graph_editor.graph_to_dict(
        G, positions, float(body.get("unit_length", 100)), int(body.get("next_node", 0)))


def graph_parse(body):
    try:
        nodes, edges, positions, unit, next_node = graph_editor.graph_from_dict(
            body.get("data"))
    except (ValueError, KeyError, TypeError) as exc:
        raise ApiError(400, "%s: %s" % (type(exc).__name__, exc))
    return {"nodes": nodes, "edges": [list(e) for e in edges],
            "positions": _positions_out(positions),
            "unit_length": unit, "next_node": next_node}


ROUTES = [
    ("GET", r"/api/health", lambda b: {"ok": True}),
    ("GET", r"/api/config", get_config),
    ("POST", r"/api/udg/make", udg_make),
    ("POST", r"/api/udg/place", udg_place),
    ("GET", r"/api/forbidden", forbidden_list),
    ("POST", r"/api/forbidden", forbidden_add),
    ("POST", r"/api/forbidden/check", forbidden_check),
    ("PATCH", r"/api/forbidden/(\d+)", forbidden_rename),
    ("DELETE", r"/api/forbidden/(\d+)", forbidden_remove),
    ("POST", r"/api/graph/serialize", graph_serialize),
    ("POST", r"/api/graph/parse", graph_parse),
]


# ------------------------------------------------------------------- server

class Handler(BaseHTTPRequestHandler):
    allowed_origin = os.environ.get("UDG_ALLOWED_ORIGIN", "*")

    def _send(self, status, payload):
        data = json.dumps(payload).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Access-Control-Allow-Origin", self.allowed_origin)
        self.end_headers()
        self.wfile.write(data)

    def do_OPTIONS(self):
        self.send_response(204)
        self.send_header("Access-Control-Allow-Origin", self.allowed_origin)
        self.send_header("Access-Control-Allow-Methods", "GET, POST, PATCH, DELETE, OPTIONS")
        self.send_header("Access-Control-Allow-Headers", "Content-Type")
        self.end_headers()

    def _dispatch(self, method):
        path = self.path.split("?", 1)[0].rstrip("/")
        for route_method, pattern, handler in ROUTES:
            match = re.fullmatch(pattern, path)
            if route_method != method or not match:
                continue
            try:
                body = {}
                length = int(self.headers.get("Content-Length") or 0)
                if length:
                    body = json.loads(self.rfile.read(length).decode("utf-8"))
                self._send(200, handler(body, *match.groups()))
            except ApiError as exc:
                self._send(exc.status, {"error": exc.message})
            except json.JSONDecodeError:
                self._send(400, {"error": "request body is not valid JSON"})
            except Exception as exc:
                self._send(500, {"error": "%s: %s" % (type(exc).__name__, exc)})
            return
        self._send(404, {"error": "no endpoint %s %s" % (method, path)})

    def do_GET(self):
        self._dispatch("GET")

    def do_POST(self):
        self._dispatch("POST")

    def do_PATCH(self):
        self._dispatch("PATCH")

    def do_DELETE(self):
        self._dispatch("DELETE")


def main():
    host = os.environ.get("UDG_HOST", "127.0.0.1")
    port = int(os.environ.get("UDG_PORT", "8000"))
    if STORE.load_error:
        print("Forbidden graphs:", STORE.load_error, file=sys.stderr)
    print("UDG API listening on http://%s:%d" % (host, port))
    ThreadingHTTPServer((host, port), Handler).serve_forever()


if __name__ == "__main__":
    main()

