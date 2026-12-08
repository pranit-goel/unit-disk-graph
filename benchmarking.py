import networkx as nx
import matplotlib.pyplot as plt
import random
import numpy as np

def minimal_non_udg(n: int) -> nx.Graph:
    if n % 2 == 0:
        if n < 8:
            raise ValueError("even case needs n >= 8 (complements of C_4 and C_6 are UDGs)")
        return nx.complement(nx.cycle_graph(n))
    if n < 5:
        raise ValueError("odd case needs n >= 5")
    g = nx.disjoint_union(nx.complete_graph(2), nx.cycle_graph(n-2))
    return nx.complement(g)

def almost_nonudg(n: int) -> nx.Graph:
    """Return an n-vertex graph formed by deleting one vertex from minimal_non_udg(n+1)."""
    if n < 0:
        raise ValueError("n must be non-negative")

    g = minimal_non_udg(n + 1).copy()
    g.remove_node(next(iter(g.nodes)))
    return nx.convert_node_labels_to_integers(g)

def non_udg(n, forbidden, p=0.5):
    g = random.choice([h for h in forbidden if h.number_of_nodes() <= n])
    nodes = list(g.nodes)
    k = len(nodes)

    A = np.zeros((n, n), dtype=int)
    for a in range(k):
        for b in range(a + 1, k):
            A[a, b] = A[b, a] = 1 if g.has_edge(nodes[a], nodes[b]) else -1

    for a in range(n):
        for b in range(a + 1, n):
            if A[a, b] == 0:
                A[a, b] = A[b, a] = 1 if random.random() < p else -1

    return nx.relabel_nodes(nx.from_numpy_array((A == 1).astype(int)), dict(zip(range(n), random.sample(range(n), n))))

def make_forbidden():
    f=[]
    f.append(nx.star_graph(6))
    G3 = nx.Graph([(0, 1), (0, 3), (1, 2), (1, 5), (2, 3), (3, 4), (4, 5)])
    G4 = nx.Graph([(0, 1), (0, 3), (1, 2), (1, 6), (2, 3), (3, 4), (4, 5), (5, 6)])
    f.extend([G3,G4,minimal_non_udg(5),minimal_non_udg(7),minimal_non_udg(9)])
    return f

forbidden=make_forbidden()
G=almost_nonudg(8)
nx.draw(G, with_labels=True, node_color="lightblue")
plt.show()


