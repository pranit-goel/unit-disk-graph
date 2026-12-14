"""
Usage: python udg.py graph.txt

graph.txt: first line n, then one edge "u v" per line, vertices 1..n.
Prints "Result: UDG." (followed by a model with radius 1) or "Result: INCONCLUSIVE."

Optional environment variables: UDG_EPS, UDG_BOUND, UDG_RESTARTS, UDG_MARGIN, UDG_SEED.
"""
import time
T0 = time.perf_counter()
import os
import sys
from fractions import Fraction

import numpy as np
from scipy.optimize import minimize

import threading
from starts import untangled_start
import networkx as nx

STEP = ["startup", time.perf_counter()]

def set_step(name):
    STEP[0], STEP[1] = name, time.perf_counter()
    log("-> " + name)

def start_heartbeat(interval=0.2):
    def run():
        while True:
            time.sleep(interval)
            log("   ... still in '%s' for %.3fs" % (STEP[0], time.perf_counter() - STEP[1]))
    threading.Thread(target=run, daemon=True).start()

LOG_PATH = os.environ.get("UDG_LOG") or os.path.join(
    os.path.dirname(os.path.abspath(__file__)), "slsqp.log")


def log(msg):
    line = "[%7.3fs] %s\n" % (time.perf_counter() - T0, msg)
    try:
        with open(LOG_PATH, "a", encoding="utf-8") as f:
            f.write(line)
    except OSError:
        # Vercel's function filesystem is read-only; its runtime captures stderr.
        sys.stderr.write(line)
        sys.stderr.flush()

def V_and_grad(z, I, J, is_edge, eps_min, edge_margin):
    P = z.reshape(-1, 2)
    diff = P[I] - P[J]
    d2 = np.sum(diff**2, axis=1)              # distance squared
    g = np.where(is_edge,
                 d2 - 1 + edge_margin,                         # edge:     want d2 <= 1
                 1 + eps_min - d2)                             # non-edge: want d2 >= 1 + eps_min
    h = np.maximum(0, g)
    V = np.sum(h**2)

    coef = 4 * h * np.where(is_edge, 1.0, -1.0) 
    grad = np.zeros_like(P)
    np.add.at(grad, I, coef[:, None] * diff)
    np.add.at(grad, J, -coef[:, None] * diff)
    return V, grad.ravel()


def check(P, I, J, is_edge):
    """Test the original conditions in exact rational arithmetic, no tolerance."""
    Q = [(Fraction(float(x)), Fraction(float(y))) for x, y in P]
    for i, j, e in zip(I, J, is_edge):
        d2 = (Q[i][0] - Q[j][0])**2 + (Q[i][1] - Q[j][1])**2
        if (d2 <= 1) != e:                    # edge needs <= 1, non-edge needs > 1
            return False
    return True
    

def solve(n, edges, eps_min=1e-3, bound=3.0, n_restarts=1000, edge_margin=1e-4,
          seed=None):
    """Vertices are 0..n-1. Returns an (n, 2) array of positions, or None."""
    log("imports done")
    rng = np.random.default_rng(seed)
    G = nx.Graph()
    G.add_nodes_from(range(n))
    G.add_edges_from(edges)
    edges = {frozenset(e) for e in edges}
    I, J = np.triu_indices(n, k=1)
    is_edge = np.array([frozenset((i, j)) in edges
                        for i, j in zip(I.tolist(), J.tolist())], dtype=bool)

    for k in range(n_restarts):
        set_step("restart %d start positions" % (k + 1))
        #z0 = rng.uniform(0, bound, 2*n)
        #z0 = fr_start(n, I, J, is_edge, rng)
        z0 = untangled_start(G, I, J, is_edge, rng)
        set_step("restart %d minimize" % (k + 1))
        history = [z0.copy()]
        res = minimize(V_and_grad, z0, args=(I, J, is_edge, eps_min, edge_margin),
                   jac=True, method="L-BFGS-B",
                   callback=lambda xk: history.append(xk.copy()),
                   options={"maxiter": 2000, "ftol": 1e-15, "gtol": 1e-10})
        #np.save(r"C:\Users\sreev\OneDrive\Documents\Pranit\benchmark\runs\h_restart%d.npy" % (k + 1),np.array(history))
        print("saved restart", k + 1, "with", len(history), "points", flush=True)
        set_step("restart %d check" % (k + 1))
        ok = check(res.x.reshape(-1, 2), I, J, is_edge)
        log("restart %d done: iters=%d V=%.1e ok=%s" % (k + 1, res.nit, res.fun, ok))
        if ok:
            return res.x.reshape(-1, 2)
    return None

def read_graph(path):
    with open(path) as f:
        lines = [line.split() for line in f if line.strip()]
    n = int(lines[0][0])
    edges = [(int(u) - 1, int(v) - 1) for u, v in lines[1:]]
    return n, edges


def main():
    if len(sys.argv) != 2:
        sys.exit("usage: python udg.py graph.txt")
    n, edges = read_graph(sys.argv[1])
    seed = os.environ.get("UDG_SEED")
    log("=== SLSQP run started ===")
    start_heartbeat()
    P = solve(n, edges,
              seed=None if seed is None else int(seed))

    if P is None:
        print("Result: INCONCLUSIVE.")
    else:
        print("Result: UDG.")
        for i, (x, y) in enumerate(P.tolist(), 1):
            print(i, repr(x), repr(y))


if __name__ == "__main__":
    main()