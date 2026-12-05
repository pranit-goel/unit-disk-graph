"""
udg_bridge.py -- glue between a graph editor and the paper's classifier
(udg_model_generator.py, "On the recognition of unit disk graphs and the
Distance Geometry Problem with Ranges").

The classifier is run unchanged as a subprocess: we feed it the prompts it
expects on stdin and parse the "Coordinates (upscaled by S)" block it prints.
Every answer is re-verified here in exact integer arithmetic before it is
returned, so a parsing slip can never produce a wrong drawing.

Public API
----------
make_udg_layout(nodes, edges, ...) -> (status, positions, message)
    status    : "UDG" | "NOT_UDG" | "INCONCLUSIVE" | "TIMEOUT" | "ERROR"
    positions : {node: (x, y)} in UNIT coordinates (two nodes are adjacent
                iff their distance is <= 1), or None unless status == "UDG"

fit_to_canvas(unit_positions, width, height, ...) -> (unit_px, {node: (px, py)})
    Chooses an integer unit length in pixels and converts the layout so that
    "distance <= unit_px" reproduces the graph exactly.
"""

import math
import os
import re
import subprocess
import sys

CLASSIFIER = os.path.join(os.path.dirname(os.path.abspath(__file__)),
                          "udg_model_generator.py")

# Edges sit at distance <= 1 exactly (tangent disks). Shrinking by a hair
# makes "<= unit" robust against floating point; non-edges are > 1 by a
# relative margin of at least ~1e-12 for the granularities used here.
SHRINK = 1 - 1e-13


# ---------------------------------------------------------------- one component

def _run_classifier(m, edges, initial_k, levels, time_limit):
    """m vertices labelled 1..m, edges as 1-based pairs.
    Returns (status, int_coords {1..m: (x, y)} or None, scale, message)."""
    lines = [str(m), "n"]                          # n, "Random instances?"
    lines += ["%d,%d" % (a, b) for a, b in edges]  # edges
    lines += ["",                                  # end of edge list
              str(initial_k), str(levels), "n"]    # k, levels, no progress
    stdin_text = "\n".join(lines) + "\n"

    env = dict(os.environ)
    env["PYTHONIOENCODING"] = "utf-8"
    if time_limit is not None:
        env["UDG_GLOBAL_SECONDS"] = str(time_limit)
        env["UDG_YES_SECONDS"] = str(max(1.0, time_limit / (2.0 * max(1, levels))))

    backstop = None if time_limit is None else 2 * time_limit + 30
    try:
        proc = subprocess.run([sys.executable, CLASSIFIER], input=stdin_text,
                              capture_output=True, text=True, env=env,
                              timeout=backstop)
    except subprocess.TimeoutExpired:
        return "TIMEOUT", None, None, "The classifier did not finish in time."
    except OSError as e:
        return "ERROR", None, None, "Could not start the classifier: %s" % e

    out = proc.stdout
    res = re.search(r"Result: (NOT UDG|UDG|INCONCLUSIVE)", out)
    if not res:
        tail = (proc.stderr or out).strip().splitlines()[-6:]
        return "ERROR", None, None, "Classifier gave no result:\n" + "\n".join(tail)

    verdict = res.group(1)

    if verdict == "NOT UDG":
        k = re.search(r"in the k=(\d+) granularity", out)
        detail = (" (no trigraph realization exists at k=%s, eps=0.7/%s)"
                  % (k.group(1), k.group(1))) if k else ""
        return "NOT_UDG", None, None, "Not a unit disk graph" + detail

    if verdict == "INCONCLUSIVE":
        if "maximum allowed run time" in out:
            return "TIMEOUT", None, None, "The classifier hit its time limit."
        return ("INCONCLUSIVE", None, None,
                "Inconclusive: a trigraph realization exists at the deepest "
                "granularity tried, but no UDG model. Try more levels.")

    # verdict == "UDG": parse the coordinates
    head = re.search(r"Coordinates \(upscaled by (\d+)\):", out)
    if not head:
        return "ERROR", None, None, "UDG reported but no coordinates found."
    scale = int(head.group(1))
    section = out[head.end():].split("Adjacency types", 1)[0]
    found = re.findall(r"^(\d+): \((-?\d+),(-?\d+)\)\s*$", section, re.M)
    coords = {int(i): (int(x), int(y)) for i, x, y in found}
    if scale <= 0 or sorted(coords) != list(range(1, m + 1)):
        return "ERROR", None, None, "Could not parse the coordinates."

    # exact verification: adjacent  <=>  squared distance <= scale^2
    edge_set = {frozenset(e) for e in edges}
    s2 = scale * scale
    for i in range(1, m + 1):
        for j in range(i + 1, m + 1):
            dx = coords[i][0] - coords[j][0]
            dy = coords[i][1] - coords[j][1]
            if ((dx * dx + dy * dy) <= s2) != (frozenset((i, j)) in edge_set):
                return ("ERROR", None, None,
                        "Verification failed for pair (%d,%d); layout rejected." % (i, j))
    return "UDG", coords, scale, "ok"


# ------------------------------------------------------------------ whole graph

def make_udg_layout(nodes, edges, initial_k=1, levels=4, time_limit=120):
    """Classify a graph with arbitrary (hashable, sortable) node ids."""
    nodes = list(nodes)
    adj = {v: set() for v in nodes}
    for u, v in edges:
        if u != v:
            adj[u].add(v)
            adj[v].add(u)

    # connected components (the classifier requires connected input)
    seen, comps = set(), []
    for v in sorted(nodes):
        if v in seen:
            continue
        comp, stack = [], [v]
        seen.add(v)
        while stack:
            x = stack.pop()
            comp.append(x)
            for y in adj[x]:
                if y not in seen:
                    seen.add(y)
                    stack.append(y)
        comps.append(sorted(comp))

    placed, x_cursor = {}, 0.0
    for comp in comps:
        if len(comp) == 1:
            local = {comp[0]: (0.0, 0.0)}
        else:
            index = {v: i + 1 for i, v in enumerate(comp)}
            cedges = sorted({(min(index[u], index[v]), max(index[u], index[v]))
                             for u in comp for v in adj[u] if u < v})
            status, coords, scale, msg = _run_classifier(
                len(comp), cedges, initial_k, levels, time_limit)
            if status != "UDG":
                return status, None, msg
            local = {v: (coords[index[v]][0] / scale, coords[index[v]][1] / scale)
                     for v in comp}

        # place components side by side, at least 2 units apart
        minx = min(p[0] for p in local.values())
        maxx = max(p[0] for p in local.values())
        for v, (x, y) in local.items():
            placed[v] = (x - minx + x_cursor, y)
        x_cursor += (maxx - minx) + 2.0

    note = "UDG layout found"
    if len(comps) > 1:
        note += " (%d components laid out side by side)" % len(comps)
    return "UDG", placed, note


# ---------------------------------------------------------------------- display

def place_centered(unit_positions, unit_px, center=(0.0, 0.0)):
    """Scale a layout (in units) to a GIVEN unit distance in pixels and centre
    its bounding box on `center`, so 'distance <= unit_px' reproduces the graph
    exactly. Returns {node: (x, y)}."""
    xs = [p[0] for p in unit_positions.values()]
    ys = [p[1] for p in unit_positions.values()]
    mx, my = (min(xs) + max(xs)) / 2.0, (min(ys) + max(ys)) / 2.0
    f = unit_px * SHRINK
    return {v: (center[0] + (x - mx) * f, center[1] + (y - my) * f)
            for v, (x, y) in unit_positions.items()}


def fit_to_canvas(unit_positions, width, height,
                  margin_x=40, margin_top=80, margin_bottom=40, max_unit=500):
    """Return (unit_px, {node: (px, py)}). unit_px is an integer so it can be
    set on an integer slider without changing the geometry."""
    xs = [p[0] for p in unit_positions.values()]
    ys = [p[1] for p in unit_positions.values()]
    minx, maxx, miny, maxy = min(xs), max(xs), min(ys), max(ys)
    bw, bh = maxx - minx, maxy - miny

    avail_w = max(1, width - 2 * margin_x)
    avail_h = max(1, height - margin_top - margin_bottom)
    candidates = [max_unit, avail_w]     # the unit bar must fit the canvas too
    if bw > 0:
        candidates.append(avail_w / bw)
    if bh > 0:
        candidates.append(avail_h / bh)
    unit_px = max(1, int(math.floor(min(candidates))))
    if bw == 0 and bh == 0:
        unit_px = 100

    f = unit_px * SHRINK
    ox = (width - bw * f) / 2.0
    oy = margin_top + (avail_h - bh * f) / 2.0
    pixels = {v: (ox + (x - minx) * f, oy + (y - miny) * f)
              for v, (x, y) in unit_positions.items()}
    return unit_px, pixels