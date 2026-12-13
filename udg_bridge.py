"""
udg_bridge.py -- adapt the SLSQP UDG search to the graph editor.

The bridge invokes slsqp_udg.py through trigraph_runner.py, checks every
returned coordinate pair against the graph, and keeps the existing API:
make_udg_layout(nodes, edges, ...) -> (status, positions, message).
"""

import math
import re
from fractions import Fraction

import networkx as nx
import trigraph_runner

def _layout_matches_graph(nodes, edges, positions):
    """Check the exact UI rule: edge iff squared distance is at most 1."""
    nodes = list(nodes)
    if set(positions) != set(nodes):
        return False
    exact = {v: (Fraction(x), Fraction(y)) for v, (x, y) in positions.items()}
    edge_set = {frozenset((u, v)) for u, v in edges if u != v}
    for offset, u in enumerate(nodes):
        for v in nodes[offset + 1:]:
            dx = exact[u][0] - exact[v][0]
            dy = exact[u][1] - exact[v][1]
            if (dx * dx + dy * dy <= 1) != (frozenset((u, v)) in edge_set):
                return False
    return True

# The SLSQP objective keeps edges below 1 and non-edges above 1 with a
# margin; this tiny shrink protects the canvas conversion from float rounding.
SHRINK = 1 - 1e-13



# ---------------------------------------------------------------- one component


def _run_slsqp(m, edges, time_limit):
    """Run SLSQP for vertices 1..m; return unit coords and a UI status.

    SLSQP produces floating-point coordinates with unit radius. A timeout or
    failed search is inconclusive: this optimizer does not prove non-UDG.
    """
    graph = nx.Graph()
    graph.add_nodes_from(range(1, m + 1))
    graph.add_edges_from(edges)

    try:
        verdict, _elapsed, output = trigraph_runner.run_trigraph(
            graph, timeout=time_limit, program=trigraph_runner.OPTIMIZER)
    except Exception as exc:
        return "ERROR", None, None, "Could not run SLSQP: %s" % exc

    if verdict == "TIMEOUT":
        return "TIMEOUT", None, None, "SLSQP did not finish in time."
    if verdict == "INCONCLUSIVE":
        return "INCONCLUSIVE", None, None, "SLSQP did not find a verified layout."
    if verdict != "UDG":
        # This optimizer does not emit NOT UDG. Keep defensive handling in
        # case a different runner program is selected later.
        return "ERROR", None, None, "Unexpected SLSQP result: %s" % verdict

    row = re.compile(
        r"^(\d+)\s+([-+]?(?:\d+(?:\.\d*)?|\.\d+)(?:[eE][-+]?\d+)?)"
        r"\s+([-+]?(?:\d+(?:\.\d*)?|\.\d+)(?:[eE][-+]?\d+)?)\s*$")
    coords = {}
    for line in output.splitlines():
        match = row.match(line.strip())
        if not match:
            continue
        vertex_id = int(match.group(1))
        if vertex_id in coords:
            return "ERROR", None, None, "SLSQP returned duplicate vertex coordinates."
        point = (float(match.group(2)), float(match.group(3)))
        if not all(math.isfinite(value) for value in point):
            return "ERROR", None, None, "SLSQP returned a non-finite coordinate."
        coords[vertex_id] = point

    if sorted(coords) != list(range(1, m + 1)):
        return "ERROR", None, None, "Could not parse all SLSQP coordinates."

    # Match slsqp_udg.check(): interpret each printed float as its exact
    # binary rational value, then apply the UI's edge iff distance <= 1 rule.
    exact = {v: (Fraction(x), Fraction(y)) for v, (x, y) in coords.items()}
    edge_set = {frozenset(edge) for edge in edges}
    for i in range(1, m + 1):
        for j in range(i + 1, m + 1):
            dx = exact[i][0] - exact[j][0]
            dy = exact[i][1] - exact[j][1]
            is_edge = dx * dx + dy * dy <= 1
            if is_edge != (frozenset((i, j)) in edge_set):
                return ("ERROR", None, None,
                        "SLSQP layout failed UI verification for pair (%d,%d)." % (i, j))

    return "UDG", coords, 1.0, "ok"



def _run_classifier(m, edges, initial_k, levels, time_limit):
    """Compatibility wrapper for callers that used the old bridge helper."""
    return _run_slsqp(m, edges, time_limit)

# ------------------------------------------------------------------ whole graph

def make_udg_layout(nodes, edges, initial_k=1, levels=4, time_limit=120):
    """Search for a layout; initial_k and levels stay for API compatibility."""
    nodes = list(nodes)
    adj = {v: set() for v in nodes}
    for u, v in edges:
        if u != v:
            adj[u].add(v)
            adj[v].add(u)

    # SLSQP accepts connected input; solve components separately.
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

        # Place components apart without changing distances inside them.
        minx = min(p[0] for p in local.values())
        maxx = max(p[0] for p in local.values())
        for v, (x, y) in local.items():
            placed[v] = (x - minx + x_cursor, y)
        x_cursor += (maxx - minx) + 2.0

    if not _layout_matches_graph(nodes, edges, placed):
        return "ERROR", None, "Placed SLSQP layout failed graph verification."

    note = "SLSQP layout found"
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