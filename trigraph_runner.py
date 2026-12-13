"""Run trigraph_udg.py (or udg.py) on a networkx graph and get its output back."""
import os
import subprocess
import sys
import tempfile
import time

import networkx as nx

HERE = os.path.dirname(os.path.abspath(__file__))
#PROGRAM = os.path.join(HERE, "trigraph_udg.py")
OPTIMIZER = os.path.join(HERE, "slsqp_udg.py")


def run_trigraph(G, timeout=120, yes_seconds=2, program=OPTIMIZER):
    """
    G           : undirected networkx graph (connected)
    timeout     : total time limit in seconds
    yes_seconds : time per granularity level spent looking for a UDG model
                  before the program starts trying to prove NOT UDG
                  (ignored by udg.py)
    program     : script to run, PROGRAM (default) or OPTIMIZER

    Returns (verdict, seconds, output). verdict is "UDG", "NOT UDG",
    "INCONCLUSIVE" or "TIMEOUT". Vertex i in the output is sorted(G.nodes)[i-1].
    """
    if not nx.is_connected(G):
        raise ValueError("%s needs a connected graph" % os.path.basename(program))

    number = {v: i for i, v in enumerate(sorted(G.nodes), 1)}
    lines = [str(G.number_of_nodes())]
    lines += ["%d %d" % (number[u], number[v]) for u, v in G.edges]

    with tempfile.TemporaryDirectory() as folder:
        path = os.path.join(folder, "graph.txt")
        with open(path, "w") as f:
            f.write("\n".join(lines) + "\n")

        env = dict(os.environ, UDG_YES_SECONDS=str(yes_seconds))
        # The overall limit is enforced here by stopping the process, so that
        # an interrupted search is never reported as an answer.
        env.pop("UDG_GLOBAL_SECONDS", None)

        start = time.perf_counter()
        try:
            run = subprocess.run([sys.executable, program, path], env=env,
                                 stdin=subprocess.DEVNULL, capture_output=True,
                                 text=True, timeout=timeout)
        except subprocess.TimeoutExpired:
            return "TIMEOUT", time.perf_counter() - start, ""
        seconds = time.perf_counter() - start

    if run.returncode != 0:
        raise RuntimeError("%s failed:\n%s" % (os.path.basename(program), run.stderr))

    for verdict in ("NOT UDG", "UDG", "INCONCLUSIVE"):
        if "Result: %s." % verdict in run.stdout:
            return verdict, seconds, run.stdout
    raise RuntimeError("No result found in output:\n" + run.stdout)

