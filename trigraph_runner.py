"""Run the selected UDG solver on a connected NetworkX graph."""
import os
import subprocess
import sys
import tempfile
import time

import networkx as nx

HERE = os.path.dirname(os.path.abspath(__file__))
OPTIMIZER = os.path.join(HERE, "slsqp_udg.py")


def run_trigraph(G, timeout=120, yes_seconds=2, program=OPTIMIZER):
    """
    G           : undirected networkx graph (connected)
    timeout     : total time limit in seconds
    yes_seconds : time per granularity level spent looking for a UDG model
                  before the program starts trying to prove NOT UDG
                  (ignored by udg.py)
    program     : solver script to run (SLSQP by default)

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

        # Vercel may add runtime-installed packages to the parent function's
        # sys.path without placing them in the child interpreter's defaults.
        # Forward those paths so the SLSQP subprocess can import numpy/scipy.
        inherited_paths = [path for path in sys.path if path]
        inherited_paths.extend(
            path for path in env.get("PYTHONPATH", "").split(os.pathsep) if path)
        env["PYTHONPATH"] = os.pathsep.join(dict.fromkeys(inherited_paths))

        start = time.perf_counter()
        try:
            run = subprocess.run([sys.executable, program, path], env=env,
                                 stdin=subprocess.DEVNULL, capture_output=True,
                                 text=True, timeout=timeout)
        except subprocess.TimeoutExpired:
            return "TIMEOUT", time.perf_counter() - start, ""
        seconds = time.perf_counter() - start

    # The child captures its own log output; forward it into Vercel's runtime
    # logs when file logging falls back to stderr on its read-only filesystem.
    if os.environ.get("VERCEL") and run.stderr:
        sys.stderr.write(run.stderr)
        sys.stderr.flush()

    if run.returncode != 0:
        raise RuntimeError("%s failed:\n%s" % (os.path.basename(program), run.stderr))

    for verdict in ("NOT UDG", "UDG", "INCONCLUSIVE"):
        if "Result: %s." % verdict in run.stdout:
            return verdict, seconds, run.stdout
    raise RuntimeError("No result found in output:\n" + run.stdout)

