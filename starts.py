import numpy as np
import networkx as nx


def crossings(P, edges):
    """Number of pairs of edges (with no shared endpoint) whose segments cross."""
    E = np.array(edges)
    A, B = P[E[:, 0]], P[E[:, 1]]
    m = len(E)
    def orient(p, q, r):
        return (q[..., 0]-p[..., 0])*(r[..., 1]-p[..., 1]) - (q[..., 1]-p[..., 1])*(r[..., 0]-p[..., 0])
    cnt = 0
    for a in range(m):
        b = np.arange(a + 1, m)
        share = (E[b, 0] == E[a, 0]) | (E[b, 0] == E[a, 1]) | (E[b, 1] == E[a, 0]) | (E[b, 1] == E[a, 1])
        b = b[~share]
        if len(b) == 0:
            continue
        o1 = orient(A[a], B[a], A[b]); o2 = orient(A[a], B[a], B[b])
        o3 = orient(A[b], B[b], A[a]); o4 = orient(A[b], B[b], B[a])
        cnt += int(np.sum((o1 * o2 < 0) & (o3 * o4 < 0)))
    return cnt


def best_scale(P, I, J, is_edge):
    """Scale the layout so that as many pairs as possible are on the correct side of distance 1."""
    d = np.linalg.norm(P[I] - P[J], axis=1)
    d = np.maximum(d, 1e-9)
    best_s, best_v = 1.0, None
    for s in np.geomspace(0.05, 20, 400):
        v = np.sum(is_edge & (s * d > 1)) + np.sum(~is_edge & (s * d <= 1))
        if best_v is None or v < best_v:
            best_s, best_v = s, v
    return best_s


def untangled_start(G, I, J, is_edge, rng, noise=0.5):
    """
    Planar embedding if G is planar, otherwise Kamada-Kawai (graph-distance
    stress layout) started from a random layout. Then scaled to fit unit
    distances as well as possible and given a little random noise so restarts differ.
    """
    nodes = sorted(G.nodes)
    planar, _ = nx.check_planarity(G)
    if planar:
        pos = nx.planar_layout(G)
    else:
        init = {v: rng.uniform(-1, 1, 2) for v in nodes}
        pos = nx.kamada_kawai_layout(G, pos=init)
    P = np.array([pos[v] for v in nodes], dtype=float)
    P *= best_scale(P, I, J, is_edge)
    P += rng.normal(0, noise, P.shape)
    return P.ravel()
