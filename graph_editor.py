import tkinter as tk
from tkinter import ttk, filedialog, messagebox, simpledialog
import networkx as nx
import json
import math
import os
import queue
import random
import tempfile
import threading

import udg_bridge        # runs the paper's classifier (udg_model_generator.py)
import forbidden_graphs  # saved list of forbidden graphs + induced-subgraph search
import disk_render       # translucent, overlap-darkening unit disks
import canvas_view       # zoom / pan transform (world <-> screen)


FILE_FORMAT_VERSION = 1


def graph_to_dict(G, positions, unit_length, next_node):
    """Everything needed to restore the drawing: vertices (with positions),
    edges, the id counter and the unit distance."""
    return {
        "version": FILE_FORMAT_VERSION,
        "next_node": next_node,
        "unit_length": unit_length,
        "nodes": [{"id": v, "x": positions[v][0], "y": positions[v][1]}
                  for v in sorted(G.nodes())],
        "edges": [[min(u, v), max(u, v)] for u, v in G.edges()],
    }


def graph_from_dict(data):
    """Validate and parse a saved graph. Returns (nodes, edges, positions,
    unit_length, next_node); raises ValueError on anything malformed, so the
    caller can leave the current graph untouched."""
    if not isinstance(data, dict) or data.get("version") != FILE_FORMAT_VERSION:
        raise ValueError("not a graph file written by this editor")

    positions = {}
    for item in data["nodes"]:
        v = item["id"]
        if isinstance(v, bool) or not isinstance(v, int) or v < 0:
            raise ValueError("bad vertex id %r" % (v,))
        if v in positions:
            raise ValueError("duplicate vertex %d" % v)
        x, y = float(item["x"]), float(item["y"])
        if not (math.isfinite(x) and math.isfinite(y)):
            raise ValueError("bad position for vertex %d" % v)
        positions[v] = (x, y)

    edges = set()
    for pair in data["edges"]:
        u, v = pair
        if u not in positions or v not in positions:
            raise ValueError("edge (%r, %r) uses an unknown vertex" % (u, v))
        if u == v:
            raise ValueError("loop at vertex %r" % (u,))
        edges.add((min(u, v), max(u, v)))

    unit = float(data.get("unit_length", 100))
    if not (math.isfinite(unit) and 0 <= unit <= 500):
        unit = 100.0
    next_node = max([int(data.get("next_node", 0))] + [v + 1 for v in positions])
    return sorted(positions), sorted(edges), positions, unit, next_node


class GraphEditor:

    # "Make UDG" settings
    UDG_INITIAL_K = 1       # first granularity: eps = 0.7 / k
    UDG_LEVELS = 4          # k, 2k, 4k, 8k  (eps = 0.7, 0.35, 0.175, 0.0875)
    UDG_TIME_LIMIT = 10     # seconds for one run

    # "Random graph" settings
    RANDOM_EDGE_PROB = 0.5  # each pair of vertices is joined with this probability
    RANDOM_MAX_VERTICES = 60

    # Unit disks drawn around the vertices of the second canvas and the UDG pop-up window.
    # Two vertices are adjacent iff their distance <= 1 unit, i.e. iff the disks
    # of DIAMETER 1 unit around them touch or overlap, so the radius is half a
    # unit. Use 1.0 instead to draw each vertex's whole neighbourhood disk.
    DISK_RADIUS_FACTOR = 0.5
    DISK_RGB = (22, 163, 74)    # same green as the unit-distance bar
    DISK_ALPHA = 0.10           # opacity of ONE disk; each overlap darkens further
    DISK_OUTLINE = "#86efac"    # light green outline around each disk
    DISK_SCALE = 2              # image is built at 1/DISK_SCALE resolution, then zoomed

    def __init__(self, root):
        self.root = root
        self.root.title("Graph Theory Editor")
        self.root.geometry("1200x750")

        # Mathematical graph
        self.G = nx.Graph()
        self.positions = {}
        self.next_node = 0
        
        # Geometric distance settings
        self.unit_length = 100
        self.distance_canvas = None

        # Editing state
        self.mode = "Move"
        self.selected = None
        self.dragging = None
        self.moved = False
        self.drag_start = None

        # Unit-disk images (one per canvas; Tk drops an image that nothing references)
        self.disk_cache = {}

        # Zoom / pan. The original graph and the distance graph (canvases 1 and 2)
        # share ONE view so they always stay aligned; the UDG canvas has its own.
        self.view_main = canvas_view.View()
        self.view_udg = canvas_view.View()
        self.udg_view_ready = False     # False -> centre the UDG view on next draw
        self.udg_win = None             # pop-up window showing the UDG realization
        self.udg_canvas = None          # its canvas (None while the window is closed)
        self.pan_state = None           # (which view, last x, last y) while panning

        # Make UDG state
        self.udg_running = False
        self.udg_queue = queue.Queue()
        self.udg_layout = None      # {node: (x, y)} in unit coordinates, or None
        self.udg_snapshot = None    # graph the running classifier was given

        # Forbidden graphs state
        self.forbidden = forbidden_graphs.ForbiddenStore()   # saved on disk
        self.sel_vertices = set()           # vertices picked in "Select" mode
        self.highlight = frozenset()        # vertices of the occurrence on display
        self.matches = []                   # occurrences found by the last check
        self.checked = False                # is the shown result about the current graph?
        self.match_summary = "No check run yet."
        self.forbid_win = None              # the "Forbidden graphs" window, if open
        self.forbid_running = False
        self.forbid_queue = queue.Queue()
        self.forbid_snapshot = None

        self.setup_interface()
        self.update_structure()
        if self.forbidden.load_error:
            messagebox.showwarning("Forbidden graphs", self.forbidden.load_error)


    def setup_interface(self):

        toolbar = ttk.Frame(self.root, padding=8)
        toolbar.pack(fill=tk.X)

        def group(buttons, last=False):
            """A cluster of toolbar buttons, followed by a separator."""
            for text, command in buttons:
                ttk.Button(toolbar, text=text, command=command).pack(side=tk.LEFT, padx=3)
            if not last:
                ttk.Separator(toolbar, orient=tk.VERTICAL).pack(
                    side=tk.LEFT, fill=tk.Y, padx=10)

        # 1. editing and the graph's own file operations
        group([("Move", lambda: self.set_mode("Move")),
               ("Add vertex", lambda: self.set_mode("Add vertex")),
               ("Add edge", lambda: self.set_mode("Add edge")),
               ("Delete vertex", lambda: self.set_mode("Delete vertex")),
               ("Delete edge", lambda: self.set_mode("Delete edge")),
               ("Select", lambda: self.set_mode("Select")),
               ("Clear graph", self.clear_graph),
               ("Save graph", self.save_graph)])

        # 2. getting a graph
        group([("Load graph", self.load_graph),
               ("Random graph", self.make_random_graph),
               ("Add complete graph", self.add_complete_graph),
               ("Add complete bipartite", self.add_complete_bipartite),
               ("Make complement", self.make_complement)])

        # 3. analysis
        group([("Make UDG", self.make_udg),
               ("Fit graph to UDG", self.fit_graph_to_udg),
               ("Forbidden graphs", self.open_forbidden_window),
               ("Check forbidden", self.check_forbidden)], last=True)
        self.udg_button = toolbar.winfo_children()[-4]
        self.check_button = toolbar.winfo_children()[-1]

        # Area containing the two graph canvases
        main = ttk.Frame(self.root)
        main.pack(fill=tk.BOTH, expand=True)

        # Unit distance control
        scale_frame = ttk.Frame(main)
        scale_frame.pack(side=tk.TOP, fill=tk.X, padx=10, pady=5)

        ttk.Label(
            scale_frame,
            text="Unit distance:"
        ).pack(side=tk.LEFT)

        self.unit_label = ttk.Label(
            scale_frame,
            text="100 px"
        )
        self.unit_label.pack(side=tk.LEFT, padx=10)

        self.unit_slider = tk.Scale(
            scale_frame,
            from_=0,
            to=500,
            orient=tk.HORIZONTAL,
            resolution=1,
            showvalue=False,
            command=self.change_unit_distance
        )
        self.unit_slider.set(100)
        self.unit_slider.pack(side=tk.LEFT, fill=tk.X, expand=True)

        # Information panel: a short horizontal bar along the bottom with three
        # columns (vertex set | edge set | adjacency list). Packed BEFORE the
        # canvases so it keeps its own height and the canvas area expands to
        # fill everything else.
        info_frame = ttk.Frame(main)
        info_frame.pack(side=tk.BOTTOM, fill=tk.X, padx=4, pady=(0, 4))
        info_frame.columnconfigure(0, weight=1, uniform="info")
        info_frame.columnconfigure(1, weight=2, uniform="info")
        info_frame.columnconfigure(2, weight=2, uniform="info")
        self.info_vertices = self.make_info_box(info_frame, 0, "Vertex set")
        self.info_edges = self.make_info_box(info_frame, 1, "Edge set")
        self.info_adjacency = self.make_info_box(info_frame, 2, "Adjacency list")

        self.graph_area = ttk.Frame(main)
        self.graph_area.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)

        # Original graph canvas
        self.canvas = tk.Canvas(
            self.graph_area,
            bg="white",
            highlightthickness=1,
            highlightbackground="gray"
        )

        self.canvas.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)

        # Distance graph canvas
        self.distance_canvas = tk.Canvas(
            self.graph_area,
            bg="white",
            highlightthickness=1,
            highlightbackground="gray"
        )

        self.distance_canvas.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)
        # the disk image is as big as the canvas, so rebuild it when the canvas is resized
        self.distance_canvas.bind("<Configure>", lambda e: self.draw_distance_graph())

        # (The UDG realization is not a canvas here: "Make UDG" opens it in a
        # pop-up window, see open_udg_window.)

        # (The old empty "unit distance indicator" canvas was removed: nothing
        # was ever drawn on it, and its default 378 px width created the gap
        # between the canvases and the info panel.)

        # Status bar
        self.status = ttk.Label(self.root, text="Mode: Move")
        self.status.pack(side=tk.BOTTOM, fill=tk.X)

        # Editing events only on the original graph
        self.canvas.bind("<Button-1>", self.on_press)
        self.canvas.bind("<B1-Motion>", self.on_drag)
        self.canvas.bind("<ButtonRelease-1>", self.on_release)

        # Zoom (mouse wheel) and pan. Canvases 1 and 2 drive the shared "main"
        # view; the UDG pop-up window binds its own "udg" view when it opens.
        self.bind_view_events(self.canvas, "main", left_drag_pans=False)
        self.bind_view_events(self.distance_canvas, "main", left_drag_pans=True)

        self.root.bind("<Escape>", self.cancel_selection)


    # ------------------------------------------------------------ Zoom / pan

    def view_for(self, which):
        return self.view_main if which == "main" else self.view_udg

    def redraw_view(self, which):
        if which == "main":
            self.draw_graph()                 # canvases 1 and 2 together
        else:
            self.draw_udg_graph()

    def ensure_udg_view(self):
        """The UDG realization is centred on world (0, 0); put the view so that
        point is in the middle of the canvas (once, until a reset or new result)."""
        if self.udg_view_ready or self.udg_canvas is None:
            return
        width, height = self.udg_canvas.winfo_width(), self.udg_canvas.winfo_height()
        if width < 100 or height < 100:       # not laid out yet: the <Configure>
            return                            # event redraws (and centres) once it is
        self.view_udg.center_world_origin(width, height, top_margin=60)
        self.udg_view_ready = True

    def reset_views(self):
        """100% zoom for canvases 1 and 2; UDG canvas re-centred at 100%."""
        self.view_main.reset()
        self.udg_view_ready = False
        self.pan_state = None
        self.draw_graph()
        self.draw_udg_graph()
        self.status.config(text="Views reset")

    def bind_view_events(self, canvas, which, left_drag_pans):
        canvas.bind("<MouseWheel>", lambda e: self.on_wheel(e, which))   # Windows, macOS
        canvas.bind("<Button-4>", lambda e: self.on_wheel(e, which, +1)) # Linux
        canvas.bind("<Button-5>", lambda e: self.on_wheel(e, which, -1))
        buttons = [2, 3]                      # middle / right (macOS reports right as 2)
        if left_drag_pans:
            buttons.append(1)
        for b in buttons:
            canvas.bind(f"<ButtonPress-{b}>", lambda e: self.start_pan(e, which))
            canvas.bind(f"<B{b}-Motion>", self.drag_pan)
            canvas.bind(f"<ButtonRelease-{b}>", self.end_pan)

    def on_wheel(self, event, which, step=None):
        """Wheel = zoom around the pointer; Shift + wheel = pan sideways."""
        if which == "udg":
            self.ensure_udg_view()
        if step is None:
            step = 1 if event.delta > 0 else -1
        view = self.view_for(which)
        if event.state & 0x1:                 # Shift held
            view.pan_by(40 * step, 0)
        else:
            view.zoom_at(event.x, event.y, canvas_view.WHEEL_STEP ** step)
        self.redraw_view(which)

    def start_pan(self, event, which):
        if which == "udg":
            self.ensure_udg_view()
        self.pan_state = [which, event.x, event.y]

    def drag_pan(self, event):
        if self.pan_state is None:
            return
        which, last_x, last_y = self.pan_state
        self.view_for(which).pan_by(event.x - last_x, event.y - last_y)
        self.pan_state = [which, event.x, event.y]
        self.redraw_view(which)

    def end_pan(self, event=None):
        self.pan_state = None

    def unit_text(self, view):
        """'Unit distance' label. The unit is stored in world units (that is what
        the slider sets); on screen it is that times the zoom, which is the length
        of the bar and the size of the disks, so show both once they differ."""
        text = f"Unit distance: {self.unit_length:.0f} px"
        if abs(view.zoom - 1.0) > 1e-9:
            text += f"  (on screen: {self.unit_length * view.zoom:.0f} px)"
        return text

    def draw_zoom_label(self, canvas, view):
        canvas.create_text(canvas.winfo_width() - 8, 14, anchor="e", fill="gray",
                           font=("Arial", 9), text=f"{view.zoom * 100:.0f}%")

    def set_mode(self, mode):
        self.mode = mode
        self.selected = None
        self.dragging = None
        self.drag_start = None
        self.moved = False
        self.status.config(text=f"Mode: {mode}")
        self.draw_graph()

    def cancel_selection(self, event=None):
        self.selected = None
        self.sel_vertices.clear()
        self.update_selection_label()
        self.draw_graph()

    def add_node(self, x, y):
        node = self.next_node
        self.next_node += 1
        self.G.add_node(node)
        self.positions[node] = (x, y)
        self.refresh()

    def add_edge(self, u, v):
        if u != v:
            self.G.add_edge(u, v)
        self.refresh()

    def delete_node(self, node):
        self.G.remove_node(node)
        del self.positions[node]
        self.selected = None
        self.refresh()

    def delete_edge(self, u, v):
        if self.G.has_edge(u, v):
            self.G.remove_edge(u, v)
        self.selected = None
        self.refresh()

    def change_unit_distance(self, value):
        self.unit_length = float(value)
        self.draw_distance_graph()
        if getattr(self, "udg_canvas", None) is not None:
            self.draw_udg_graph()      # the UDG window shares this unit distance
        self.update_structure()

    # ------------------------------------------------------- Forbidden graphs

    def forbid_ui_alive(self):
        return self.forbid_win is not None and bool(self.forbid_win.winfo_exists())

    def open_forbidden_window(self):
        if self.forbid_ui_alive():
            self.forbid_win.lift()
            return

        win = tk.Toplevel(self.root)
        win.title("Forbidden graphs")
        win.geometry("840x620")
        win.protocol("WM_DELETE_WINDOW", self.close_forbidden_window)
        self.forbid_win = win

        # ---- left: the saved list, a preview, and ways to add to it
        left = ttk.Frame(win, padding=8)
        left.pack(side=tk.LEFT, fill=tk.Y)

        ttk.Label(left, text="Saved forbidden graphs").pack(anchor="w")
        self.forbid_list = tk.Listbox(left, width=32, height=11, exportselection=False)
        self.forbid_list.pack(fill=tk.X, pady=4)
        self.forbid_list.bind("<<ListboxSelect>>",
                              lambda e: self.draw_forbidden_preview())

        self.forbid_preview = tk.Canvas(
            left, width=270, height=190, bg="white",
            highlightthickness=1, highlightbackground="gray")
        self.forbid_preview.pack(pady=4)

        row = ttk.Frame(left)
        row.pack(fill=tk.X)
        ttk.Button(row, text="Rename", command=self.rename_forbidden).pack(
            side=tk.LEFT, padx=2)
        ttk.Button(row, text="Delete", command=self.delete_forbidden).pack(
            side=tk.LEFT, padx=2)

        ttk.Separator(left, orient=tk.HORIZONTAL).pack(fill=tk.X, pady=8)

        ttk.Label(left, text="Add to the list").pack(anchor="w")
        ttk.Button(left, text="Add whole current graph",
                   command=self.add_forbidden_whole).pack(fill=tk.X, pady=2)
        ttk.Button(left, text="Add selected vertices (induced)",
                   command=self.add_forbidden_selected).pack(fill=tk.X, pady=2)
        self.sel_label = ttk.Label(left, text="", wraplength=260, justify=tk.LEFT)
        self.sel_label.pack(anchor="w", pady=4)
        ttk.Button(left, text="Clear selection",
                   command=self.cancel_selection).pack(anchor="w")

        # ---- right: check and results
        right = ttk.Frame(win, padding=8)
        right.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)

        self.forbid_check_btn = ttk.Button(
            right, text="Check current graph", command=self.check_forbidden)
        self.forbid_check_btn.pack(anchor="w")
        self.forbid_summary = ttk.Label(right, text="", wraplength=440,
                                        justify=tk.LEFT)
        self.forbid_summary.pack(anchor="w", pady=6)

        ttk.Label(right, text="Occurrences (click one to highlight it)").pack(
            anchor="w")
        box = ttk.Frame(right)
        box.pack(fill=tk.BOTH, expand=True)
        self.match_list = tk.Listbox(box, exportselection=False)
        scroll = ttk.Scrollbar(box, orient=tk.VERTICAL, command=self.match_list.yview)
        self.match_list.config(yscrollcommand=scroll.set)
        self.match_list.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)
        scroll.pack(side=tk.LEFT, fill=tk.Y)
        self.match_list.bind("<<ListboxSelect>>", self.on_match_selected)

        ttk.Button(right, text="Clear highlight",
                   command=self.clear_highlight).pack(anchor="w", pady=4)

        self.forbid_check_btn.config(
            state=tk.DISABLED if self.forbid_running else tk.NORMAL)
        self.refresh_forbidden_list()
        self.update_selection_label()
        self.show_matches()

    def close_forbidden_window(self):
        if self.forbid_win is not None:
            self.forbid_win.destroy()
        self.forbid_win = None

    # -- the saved list

    def selected_forbidden_index(self):
        if not self.forbid_ui_alive():
            return None
        chosen = self.forbid_list.curselection()
        return chosen[0] if chosen else None

    def refresh_forbidden_list(self, select=None):
        if not self.forbid_ui_alive():
            return
        self.forbid_list.delete(0, tk.END)
        for item in self.forbidden.items:
            self.forbid_list.insert(
                tk.END, f"{item['name']}   (n={item['n']}, m={len(item['edges'])})")
        if select is not None and 0 <= select < len(self.forbidden.items):
            self.forbid_list.selection_set(select)
        self.draw_forbidden_preview()

    def draw_forbidden_preview(self):
        if not self.forbid_ui_alive():
            return
        canvas = self.forbid_preview
        canvas.delete("all")
        index = self.selected_forbidden_index()
        if index is None or index >= len(self.forbidden.items):
            canvas.create_text(135, 95, text="Select a graph to preview it",
                               fill="gray")
            return

        item = self.forbidden.items[index]
        n, w, h = item["n"], 270, 190
        cx, cy, r = w / 2, h / 2, min(w, h) / 2 - 26
        pos = {}
        for i in range(n):
            a = 2 * math.pi * i / n - math.pi / 2
            pos[i] = (cx + r * math.cos(a), cy + r * math.sin(a)) if n > 1 else (cx, cy)
        for u, v in item["edges"]:
            canvas.create_line(*pos[u], *pos[v], fill="black", width=2)
        for i, (x, y) in pos.items():
            canvas.create_oval(x - 11, y - 11, x + 11, y + 11,
                               fill="skyblue", outline="black", width=2)
            canvas.create_text(x, y, text=str(i), font=("Arial", 9, "bold"))

    def add_forbidden_whole(self):
        if self.G.number_of_nodes() == 0:
            messagebox.showinfo("Nothing to add", "The current graph is empty.",
                                parent=self.forbid_win)
            return
        self.add_forbidden(list(self.G.nodes()), list(self.G.edges()))

    def add_forbidden_selected(self):
        if not self.sel_vertices:
            messagebox.showinfo(
                "Nothing selected",
                "Choose the 'Select' mode in the toolbar, click the vertices "
                "you want, then press this button again.",
                parent=self.forbid_win)
            return
        sub = self.G.subgraph(self.sel_vertices)
        self.add_forbidden(list(sub.nodes()), list(sub.edges()))

    def add_forbidden(self, nodes, edges):
        name = simpledialog.askstring(
            "Name", "Name for this forbidden graph:", parent=self.forbid_win,
            initialvalue=f"Graph {len(self.forbidden.items) + 1}")
        if name is None:
            return
        try:
            ok, message = self.forbidden.add(name, nodes, edges)
        except OSError as exc:
            messagebox.showerror("Could not save", str(exc), parent=self.forbid_win)
            return
        if ok:
            self.refresh_forbidden_list(select=len(self.forbidden.items) - 1)
        else:
            messagebox.showinfo("Not added", message, parent=self.forbid_win)
        self.status.config(text=f"Forbidden graphs: {message}")

    def rename_forbidden(self):
        index = self.selected_forbidden_index()
        if index is None:
            return
        name = simpledialog.askstring(
            "Rename", "New name:", parent=self.forbid_win,
            initialvalue=self.forbidden.items[index]["name"])
        if name is None:
            return
        try:
            self.forbidden.rename(index, name)
        except OSError as exc:
            messagebox.showerror("Could not save", str(exc), parent=self.forbid_win)
        self.refresh_forbidden_list(select=index)

    def delete_forbidden(self):
        index = self.selected_forbidden_index()
        if index is None:
            return
        name = self.forbidden.items[index]["name"]
        if not messagebox.askyesno("Delete", f"Delete '{name}' from the list?",
                                   parent=self.forbid_win):
            return
        try:
            self.forbidden.remove(index)
        except OSError as exc:
            messagebox.showerror("Could not save", str(exc), parent=self.forbid_win)
        self.refresh_forbidden_list()

    def update_selection_label(self):
        if not self.forbid_ui_alive():
            return
        if self.sel_vertices:
            text = f"Selected vertices: {sorted(self.sel_vertices)}"
        else:
            text = "No vertices selected (use the Select mode in the toolbar)."
        self.sel_label.config(text=text)

    # -- checking the current graph

    def set_check_enabled(self, enabled):
        state = tk.NORMAL if enabled else tk.DISABLED
        self.check_button.config(state=state)
        if self.forbid_ui_alive():
            self.forbid_check_btn.config(state=state)

    def check_forbidden(self):
        """Search the current graph for every saved forbidden graph as an INDUCED
        subgraph (in a background thread), then highlight the first occurrence."""
        if self.forbid_running:
            return
        self.open_forbidden_window()
        if not self.forbidden.items:
            messagebox.showinfo("Forbidden graphs",
                                "The list is empty. Add a forbidden graph first.",
                                parent=self.forbid_win)
            return
        if self.G.number_of_nodes() == 0:
            self.status.config(text="Forbidden graphs: the current graph is empty")
            return

        graph = self.G.copy()                       # the worker uses its own copy
        items = [dict(item) for item in self.forbidden.items]
        self.forbid_snapshot = self.graph_signature()
        self.forbid_running = True
        self.set_check_enabled(False)
        self.status.config(text="Checking for forbidden induced subgraphs...")

        def worker():
            try:
                result = forbidden_graphs.check_all(graph, items)
            except Exception as exc:
                result = exc
            self.forbid_queue.put(result)

        threading.Thread(target=worker, daemon=True).start()
        self.root.after(150, self.poll_forbidden_result)

    def poll_forbidden_result(self):
        try:
            result = self.forbid_queue.get_nowait()
        except queue.Empty:
            self.root.after(150, self.poll_forbidden_result)
            return

        self.forbid_running = False
        self.set_check_enabled(True)

        if isinstance(result, Exception):
            self.status.config(text="Forbidden graphs: check failed")
            messagebox.showerror("Check failed", f"{type(result).__name__}: {result}")
            return
        if self.graph_signature() != self.forbid_snapshot:
            self.status.config(text="Forbidden graphs: the graph was edited during "
                                    "the check; result discarded, check again")
            return

        matches, truncated = result
        self.matches = matches
        self.checked = True
        self.highlight = matches[0]["vertices"] if matches else frozenset()

        if matches:
            counts = {}
            for m in matches:
                counts[m["name"]] = counts.get(m["name"], 0) + 1
            found = ", ".join(f"{name} x{count}" for name, count in counts.items())
            summary = (f"Contains forbidden induced subgraphs: {found}. "
                       "The first occurrence is shown in red.")
            if truncated:
                summary += " (Occurrence list capped for: " + ", ".join(truncated) + ".)"
            self.status.config(text="Forbidden graphs: found " + found)
        else:
            summary = (f"No forbidden induced subgraph found "
                       f"({len(self.forbidden.items)} graph(s) checked).")
            self.status.config(text="Forbidden graphs: none found")
        self.match_summary = summary

        self.show_matches(select_first=True)
        self.draw_original_graph(self.canvas)

    def show_matches(self, select_first=False):
        """Fill the results part of the window (if it is open)."""
        if not self.forbid_ui_alive():
            return
        self.forbid_summary.config(text=self.match_summary)
        self.match_list.delete(0, tk.END)
        for m in self.matches:
            self.match_list.insert(tk.END, f"{m['name']}:  {sorted(m['vertices'])}")
        if select_first and self.matches:
            self.match_list.selection_set(0)

    def on_match_selected(self, event=None):
        chosen = self.match_list.curselection()
        if not chosen or chosen[0] >= len(self.matches):
            return
        m = self.matches[chosen[0]]
        self.highlight = m["vertices"]
        self.draw_original_graph(self.canvas)
        self.status.config(
            text=f"Highlighted {m['name']}: vertices {sorted(m['vertices'])}")

    def clear_highlight(self):
        self.highlight = frozenset()
        if self.forbid_ui_alive():
            self.match_list.selection_clear(0, tk.END)
        self.draw_original_graph(self.canvas)

    # ------------------------------------------------- Clear / Save / Load

    def reset_view_state(self):
        """Interaction state that must not survive a change of graph."""
        self.selected = None
        self.dragging = None
        self.drag_start = None
        self.moved = False
        self.sel_vertices = set()
        self.pan_state = None
        self.view_main.reset()              # a new graph is shown at 100%, unpanned

    def clear_graph(self):
        if self.G.number_of_nodes() == 0:
            self.status.config(text="Clear graph: the graph is already empty")
            return
        if not messagebox.askyesno(
                "Clear graph",
                "Remove all vertices and edges? This cannot be undone "
                "(use Save graph first to keep a copy)."):
            return
        self.G.clear()
        self.positions = {}
        self.next_node = 0                  # vertex ids start again from 0
        self.reset_view_state()
        self.refresh()                      # also clears the UDG box and any highlight
        self.status.config(text="Graph cleared")

    def save_graph(self):
        if self.G.number_of_nodes() == 0:
            self.status.config(text="Save graph: the graph is empty, nothing to save")
            return
        path = filedialog.asksaveasfilename(
            title="Save graph", defaultextension=".json",
            filetypes=[("Graph files", "*.json"), ("All files", "*.*")])
        if not path:                        # dialog cancelled
            return

        data = graph_to_dict(self.G, self.positions, self.unit_length, self.next_node)
        folder = os.path.dirname(os.path.abspath(path))
        tmp = None
        try:
            fd, tmp = tempfile.mkstemp(prefix=".graph_", suffix=".tmp", dir=folder)
            with os.fdopen(fd, "w", encoding="utf-8") as f:
                json.dump(data, f, indent=1)
            os.replace(tmp, path)           # atomic: never leaves a half-written file
        except OSError as exc:
            if tmp and os.path.exists(tmp):
                os.remove(tmp)
            self.status.config(text="Save graph: failed")
            messagebox.showerror("Could not save", str(exc))
            return
        self.status.config(
            text=f"Saved {self.G.number_of_nodes()} vertices and "
                 f"{self.G.number_of_edges()} edges to {path}")

    def load_graph(self):
        path = filedialog.askopenfilename(
            title="Load graph",
            filetypes=[("Graph files", "*.json"), ("All files", "*.*")])
        if not path:
            return
        try:
            with open(path, "r", encoding="utf-8") as f:
                data = json.load(f)
            nodes, edges, positions, unit, next_node = graph_from_dict(data)
        except (OSError, ValueError, KeyError, TypeError) as exc:
            # nothing has been touched yet, so the current graph is safe
            self.status.config(text="Load graph: failed")
            messagebox.showerror("Could not load", f"{type(exc).__name__}: {exc}")
            return

        order = sorted(nodes)
        self.append_graph(len(order),
                          [(order.index(u), order.index(v)) for u, v in edges],
                          [positions[v] for v in order], "Loaded")

    # ------------------------------------------- adding graphs / complement

    def append_graph(self, n, edges, layout, what):
        """Add a graph with vertices 0..n-1 to the current one (new vertex ids
        continue from next_node, so numbering stays consistent). `layout` is a
        list of n positions, or None for a circle. Placed at the visible centre."""
        self.root.update_idletasks()
        w, h = self.canvas.winfo_width(), self.canvas.winfo_height()
        if w < 100 or h < 100:
            w, h = 400, 500
        cx, cy = self.view_main.to_world(w / 2, h / 2)
        if layout is None:
            r = max(30, min(w, h) / (2 * self.view_main.zoom) - 40)
            layout = [(r * math.cos(2 * math.pi * i / n - math.pi / 2),
                       r * math.sin(2 * math.pi * i / n - math.pi / 2)) if n > 1
                      else (0, 0) for i in range(n)]
        mx = (min(p[0] for p in layout) + max(p[0] for p in layout)) / 2
        my = (min(p[1] for p in layout) + max(p[1] for p in layout)) / 2
        ids = []
        for i in range(n):
            v = self.next_node
            self.next_node += 1
            ids.append(v)
            self.G.add_node(v)
            self.positions[v] = (cx + layout[i][0] - mx, cy + layout[i][1] - my)
        for a, b in edges:
            self.G.add_edge(ids[a], ids[b])
        self.selected = None
        self.sel_vertices = set()
        self.dragging = None
        self.refresh()
        self.status.config(text=f"{what}: added {n} vertices and {len(edges)} edges")

    def add_complete_graph(self):
        n = simpledialog.askinteger("Complete graph", "Number of vertices:",
                                    parent=self.root, minvalue=1,
                                    maxvalue=self.RANDOM_MAX_VERTICES)
        if n is not None:
            self.append_graph(n, [(i, j) for i in range(n) for j in range(i + 1, n)],
                              None, "Complete graph")

    def add_complete_bipartite(self):
        m = simpledialog.askinteger("Complete bipartite graph", "Size of first part:",
                                    parent=self.root, minvalue=1,
                                    maxvalue=self.RANDOM_MAX_VERTICES)
        if m is None:
            return
        n = simpledialog.askinteger("Complete bipartite graph", "Size of second part:",
                                    parent=self.root, minvalue=1,
                                    maxvalue=self.RANDOM_MAX_VERTICES)
        if n is None:
            return
        gap = 60
        layout = [(0, i * gap) for i in range(m)] + [(200, j * gap) for j in range(n)]
        self.append_graph(m + n, [(i, m + j) for i in range(m) for j in range(n)],
                          layout, "Complete bipartite graph")

    def make_complement(self):
        """Complement of the selected vertices (induced part) or of the whole graph."""
        vs = [v for v in self.sel_vertices if v in self.G] or list(self.G.nodes())
        if len(vs) < 2:
            self.status.config(text="Complement: need at least 2 vertices")
            return
        old = {frozenset(e) for e in self.G.subgraph(vs).edges()}
        self.G.remove_edges_from([tuple(e) for e in old])
        for i, u in enumerate(vs):
            for v in vs[i + 1:]:
                if frozenset((u, v)) not in old:
                    self.G.add_edge(u, v)
        self.refresh()
        self.status.config(text=f"Complement taken on {len(vs)} vertices")

    # ------------------------------------------------------------ Random graph

    def make_random_graph(self):
        """Replace the current graph by a random G(n, p) graph. The result is an
        ordinary graph in the editor: vertices 0..n-1 placed on a circle, fully
        editable with the usual modes."""
        n = simpledialog.askinteger(
            "Random graph", "Number of vertices:",
            parent=self.root, minvalue=1, maxvalue=self.RANDOM_MAX_VERTICES)
        if n is None:                       # dialog cancelled
            return

        edges = [(i, j) for i in range(n) for j in range(i + 1, n)
                 if random.random() < self.RANDOM_EDGE_PROB]
        self.append_graph(n, edges, None, "Random graph")
        self.status.config(
            text=f"Random graph: {n} vertices, {self.G.number_of_edges()} edges "
                 f"(p = {self.RANDOM_EDGE_PROB})")

    # ---------------------------------------------------------------- Make UDG

    def udg_window_alive(self):
        return self.udg_win is not None and bool(self.udg_win.winfo_exists())

    def open_udg_window(self):
        """Show the UDG realization in a pop-up window (own zoom / pan view)."""
        if self.udg_window_alive():
            self.udg_win.lift()
            self.draw_udg_graph()
            return
        win = tk.Toplevel(self.root)
        win.title("UDG realization")
        w, h = 620, 680
        self.root.update_idletasks()
        x = self.root.winfo_rootx() + (self.root.winfo_width() - w) // 2
        y = self.root.winfo_rooty() + (self.root.winfo_height() - h) // 2
        win.geometry(f"{w}x{h}+{max(0, x)}+{max(0, y)}")      # centred on the editor
        win.protocol("WM_DELETE_WINDOW", self.close_udg_window)
        canvas = tk.Canvas(win, bg="white", highlightthickness=0)
        canvas.pack(fill=tk.BOTH, expand=True)
        canvas.bind("<Configure>", lambda e: self.draw_udg_graph())
        self.udg_win, self.udg_canvas = win, canvas
        self.udg_view_ready = False                 # centre on first draw
        self.bind_view_events(canvas, "udg", left_drag_pans=True)
        win.update_idletasks()                       # real canvas size before drawing
        self.draw_udg_graph()

    def close_udg_window(self):
        if self.udg_canvas is not None:
            self.disk_cache.pop(self.udg_canvas, None)
        if self.udg_win is not None:
            self.udg_win.destroy()
        self.udg_win = self.udg_canvas = None
        self.udg_view_ready = False
        self.pan_state = None

    def make_udg(self):
        """Run the classifier in a background thread (it can take a while) and,
        if the graph is a unit disk graph, show the realization it found in a
        pop-up window. The graph in the editor is not changed."""
        if self.udg_running:
            return
        if self.G.number_of_nodes() == 0:
            self.status.config(text="Make UDG: the graph is empty")
            return
        if self.udg_layout:                  # edits clear it, so it is still current
            self.open_udg_window()
            self.status.config(text="Make UDG: showing the realization already found")
            return

        # warn first if a forbidden graph occurs as an induced subgraph
        if self.forbidden.items:
            try:
                matches, _ = forbidden_graphs.check_all(self.G, self.forbidden.items)
            except Exception:
                matches = []
            if matches:
                names = sorted({m["name"] for m in matches})
                if not messagebox.askyesno(
                        "Forbidden graph found",
                        "Forbidden graph found: " + ", ".join(names) +
                        ".\n\nDo you want to proceed with Make UDG?"):
                    self.status.config(text="Make UDG cancelled (forbidden graph found)")
                    return

        nodes = list(self.G.nodes())
        edges = list(self.G.edges())
        self.udg_snapshot = self.graph_signature()

        self.udg_running = True
        self.udg_button.config(state=tk.DISABLED)
        self.status.config(
            text=f"Make UDG: running classifier (up to {self.UDG_TIME_LIMIT}s)...")

        def worker():
            try:
                result = udg_bridge.make_udg_layout(
                    nodes, edges,
                    initial_k=self.UDG_INITIAL_K,
                    levels=self.UDG_LEVELS,
                    time_limit=self.UDG_TIME_LIMIT)
            except Exception as exc:      # never let the thread die silently
                result = ("ERROR", None, f"{type(exc).__name__}: {exc}")
            self.udg_queue.put(result)

        threading.Thread(target=worker, daemon=True).start()
        self.root.after(200, self.poll_udg_result)

    def poll_udg_result(self):
        try:
            status, unit_positions, message = self.udg_queue.get_nowait()
        except queue.Empty:
            self.root.after(200, self.poll_udg_result)
            return

        self.udg_running = False
        self.udg_button.config(state=tk.NORMAL)

        if status == "UDG":
            if self.graph_signature() != self.udg_snapshot:
                self.status.config(
                    text="Make UDG: the graph was edited while the classifier ran; "
                         "result discarded, press Make UDG again")
                return
            self.udg_layout = unit_positions
            self.udg_view_ready = False          # show a new result centred, at 100%
            self.open_udg_window()
            self.status.config(text=f"Make UDG: {message}")
        elif status == "NOT_UDG":
            self.status.config(text="Make UDG: not a unit disk graph")
            messagebox.showinfo("Not a unit disk graph", message)
        elif status in ("INCONCLUSIVE", "TIMEOUT"):
            self.status.config(text=f"Make UDG: {status.lower()}")
            messagebox.showwarning("No answer", message)
        else:
            self.status.config(text="Make UDG: error")
            messagebox.showerror("Make UDG failed", message)

    def fit_graph_to_udg(self):
        """Optional, user-triggered: move the vertices of the original graph to
        the positions of the UDG realization shown in the UDG pop-up window, at the
        CURRENT unit distance (the one shared by the slider and all canvases).
        Only positions change, not the graph and not the unit distance."""
        if not self.udg_layout:
            self.status.config(
                text="Fit graph to UDG: no UDG realization yet, press 'Make UDG' first")
            return
        if set(self.udg_layout) != set(self.G.nodes()):     # defensive; edits clear it
            self.status.config(text="Fit graph to UDG: realization is out of date")
            return
        unit_px = self.unit_length
        if unit_px < 1:
            self.status.config(
                text="Fit graph to UDG: the unit distance is 0, raise the slider first")
            return

        self.root.update_idletasks()
        width = self.canvas.winfo_width()
        height = self.canvas.winfo_height()
        if width < 100 or height < 100:      # window not laid out yet
            width, height = 400, 500

        # centre the realization on whatever the canvas currently shows,
        # at the current zoom, so it lands in view
        center = self.view_main.to_world(width / 2.0, height / 2.0)
        world = udg_bridge.place_centered(self.udg_layout, unit_px, center)

        self.positions = {v: world[v] for v in self.G.nodes()}
        self.draw_graph()                    # not refresh(): that would clear the layout
        self.update_structure()
        self.status.config(
            text=f"Fit graph to UDG: vertices moved to the centre of the view "
                 f"(unit distance {unit_px:.0f} px); zoom out if it is larger than the canvas")

    def graph_signature(self):
        """Vertices and edges, independent of positions (to detect edits)."""
        return (frozenset(self.G.nodes()),
                frozenset(frozenset(e) for e in self.G.edges()))

    def draw_unit_disks(self, canvas, points, unit_px):
        """Translucent disks of diameter `unit_px` around each point; where disks
        overlap the colour gets darker. Must be called right after
        canvas.delete("all") so the disks end up underneath everything else.

        Tk canvas items cannot be transparent, so the shading is rendered into
        one PhotoImage (see disk_render.py) that covers the whole canvas."""
        radius = unit_px * self.DISK_RADIUS_FACTOR
        width, height = canvas.winfo_width(), canvas.winfo_height()
        if radius < 1 or not points or width < 2 or height < 2:
            return

        centers = [(float(x), float(y)) for x, y in points]
        key = (tuple((round(x, 1), round(y, 1)) for x, y in centers),
               round(radius, 2), width, height)
        cached = self.disk_cache.get(canvas)
        if cached is not None and cached[0] == key:
            image = cached[1]                       # nothing changed: reuse
        else:
            try:
                scale = self.DISK_SCALE
                w, h, data = disk_render.photo_data(
                    centers, radius, width, height, scale,
                    self.DISK_RGB, self.DISK_ALPHA)
                small = tk.PhotoImage(master=canvas, width=w, height=h)
                small.put(data, to=(0, 0))
                image = small.zoom(scale) if scale > 1 else small
            except Exception as exc:                # never break drawing over shading
                image = None
                self.status.config(text=f"Unit disks: shading unavailable ({exc})")
            self.disk_cache[canvas] = (key, image)

        if image is not None:
            canvas.create_image(0, 0, image=image, anchor="nw")
        for x, y in centers:                        # crisp outline of every disk
            canvas.create_oval(x - radius, y - radius, x + radius, y + radius,
                               outline=self.DISK_OUTLINE, width=1)

    def draw_udg_graph(self):
        """The UDG realization found by the classifier, drawn in the pop-up window
        at the same unit distance as the slider / second canvas (there is no
        separate unit). Vertices that share a point are drawn as ONE orange
        circle listing all of them. Never touches self.positions or the slider."""
        canvas = self.udg_canvas
        if canvas is None:                       # window is closed
            return
        canvas.delete("all")

        self.ensure_udg_view()
        view = self.view_udg
        unit_px = self.unit_length

        # World positions: the layout scaled to the shared unit distance and
        # centred on world (0, 0); the view (zoom / pan) maps them to the screen.
        world, screen = None, None
        if self.udg_layout and unit_px >= 1:
            world = udg_bridge.place_centered(self.udg_layout, unit_px)
            screen = {v: view.to_screen(*p) for v, p in world.items()}
            self.draw_unit_disks(canvas, list(screen.values()),
                                 unit_px * view.zoom)                     # underneath

        canvas.create_text(12, 14, text="UDG realization", anchor="w",
                           fill="#16a34a", font=("Arial", 10, "bold"))
        self.draw_zoom_label(canvas, view)

        if not self.udg_layout:
            canvas.create_text(12, 40, anchor="nw", fill="gray",
                               text="Press 'Make UDG' to compute\na unit disk realization.")
            return
        if unit_px < 1:
            canvas.create_text(12, 40, anchor="nw", fill="gray",
                               text="The unit distance is 0:\nraise the slider to see\nthe realization.")
            return

        # unit-distance indicator (its length follows the zoom)
        x, y = 30, 40
        bar = unit_px * view.zoom
        for (x1, y1, x2, y2, w) in ((x, y, x + bar, y, 4),
                                    (x, y - 6, x, y + 6, 2),
                                    (x + bar, y - 6, x + bar, y + 6, 2)):
            canvas.create_line(x1, y1, x2, y2, fill="#16a34a", width=w)
        canvas.create_text(x, y + 16, anchor="w", fill="#16a34a",
                           text=self.unit_text(view))

        # Group vertices that sit at the same point (the realization may place
        # several there; the coordinates come from exact integers, so equal
        # points compare equal after rounding off float noise).
        groups = {}
        for node in sorted(world):
            key = (round(world[node][0], 6), round(world[node][1], 6))
            groups.setdefault(key, []).append(node)
        group_list = list(groups.values())         # each: vertices sharing a point

        # edges = every pair of points within one unit (this reproduces the graph
        # exactly); the test uses world units so it never depends on the zoom
        for i, a in enumerate(group_list):
            for b in group_list[i + 1:]:
                (wx1, wy1), (wx2, wy2) = world[a[0]], world[b[0]]
                if math.hypot(wx2 - wx1, wy2 - wy1) <= unit_px:
                    (x1, y1), (x2, y2) = screen[a[0]], screen[b[0]]
                    canvas.create_line(x1, y1, x2, y2, fill="#16a34a", width=2)

        for members in group_list:
            px, py = screen[members[0]]
            if len(members) == 1:
                r = 16
                canvas.create_oval(px - r, py - r, px + r, py + r,
                                   fill="skyblue", outline="black", width=2)
                canvas.create_text(px, py, text=str(members[0]),
                                   font=("Arial", 10, "bold"))
            else:                                  # several vertices at one point
                r = 20
                canvas.create_oval(px - r, py - r, px + r, py + r,
                                   fill="#fdba74", outline="#c2410c", width=3)
                canvas.create_text(px, py, text=",".join(str(m) for m in members),
                                   font=("Arial", 8, "bold"))
                canvas.create_text(px + r, py - r, text=f"x{len(members)}",
                                   anchor="sw", fill="#c2410c",
                                   font=("Arial", 9, "bold"))

        stacked = [m for m in group_list if len(m) > 1]
        if stacked:
            canvas.create_text(
                12, canvas.winfo_height() - 10, anchor="sw", fill="#c2410c",
                width=max(100, canvas.winfo_width() - 24),
                text="Vertices at the same point (orange): " +
                     "   ".join("{" + ",".join(str(m) for m in g) + "}" for g in stacked))

    def find_node(self, x, y):
        """Vertex under the screen point (x, y); vertices keep a constant size
        on screen whatever the zoom."""
        radius = 18
        for node, (wx, wy) in self.positions.items():
            nx_, ny_ = self.view_main.to_screen(wx, wy)
            distance = math.hypot(x - nx_,y - ny_)
            if distance <= radius:
                return node
        return None

    def on_press(self, event):
        node = self.find_node(event.x, event.y)
        self.dragging = None
        self.moved = False
        self.drag_start = (event.x, event.y)
        self.pan_state = None

        if self.mode == "Move":
            if node is not None:
                self.dragging = node
            else:
                # dragging empty space pans the (shared) view
                self.start_pan(event, "main")

        elif self.mode == "Add vertex":
            if node is None:
                self.add_node(*self.view_main.to_world(event.x, event.y))

        elif self.mode == "Add edge":
            if node is not None:
                self.handle_edge_selection(node)

        elif self.mode == "Delete vertex":
            if node is not None:
                self.delete_node(node)

        elif self.mode == "Delete edge":
            if node is not None:
                self.handle_edge_deletion(node)

        elif self.mode == "Select":
            # click a vertex to add it to / remove it from the selection
            if node is not None:
                self.sel_vertices ^= {node}
                self.update_selection_label()
                self.draw_graph()


    def on_drag(self, event):
        if self.mode != "Move":
            return
        if self.pan_state is not None:          # dragging empty space
            self.drag_pan(event)
            return
        if self.dragging is None:
            return

        x0, y0 = self.drag_start
        if math.hypot(event.x - x0, event.y - y0) > 3:
            self.moved = True
        if self.moved:
            self.positions[self.dragging] = self.view_main.to_world(event.x, event.y)
            # Coordinates change, graph structure does not.
            self.draw_graph()

    def on_release(self, event):
        self.dragging = None
        self.drag_start = None
        self.pan_state = None

    def handle_edge_selection(self, node):
        if self.selected is None:
            self.selected = node
            self.draw_graph()
            self.status.config(text=f"Mode: Add edge | First vertex: {node}")

        else:
            if self.selected != node:
                self.add_edge(self.selected, node)
            self.selected = None
            self.draw_graph()
            self.status.config(text="Mode: Add edge")

    def handle_edge_deletion(self, node):
        if self.selected is None:
            self.selected = node
            self.draw_graph()
            self.status.config(text=f"Mode: Delete edge | First vertex: {node}")

        else:
            if self.selected != node:
                self.delete_edge(self.selected, node)
            self.selected = None
            self.draw_graph()
            self.status.config(text="Mode: Delete edge")

    
    def draw_original_graph(self, canvas):
        canvas.delete("all")
        view = self.view_main
        # Actual graph edges (edges of a highlighted induced subgraph in red)
        for u, v in self.G.edges():
            x1, y1 = view.to_screen(*self.positions[u])
            x2, y2 = view.to_screen(*self.positions[v])
            if u in self.highlight and v in self.highlight:
                canvas.create_line(x1, y1, x2, y2,fill="#dc2626",width=5)
            else:
                canvas.create_line(x1, y1, x2, y2,fill="black",width=2)

        # Vertices
        for node, world in self.positions.items():
            x, y = view.to_screen(*world)
            radius = 16
            outline, outline_width = "black", 2
            if node == self.selected:
                color = "orange"
            elif node in self.highlight:
                color, outline, outline_width = "#f87171", "#991b1b", 3
            elif node in self.sel_vertices:
                color = "#fde047"
            else:
                color = "skyblue"

            canvas.create_oval(x-radius, y-radius,x+radius, y+radius,fill=color,outline=outline, width=outline_width)

            canvas.create_text(x, y,text=str(node),font=("Arial", 10, "bold"))

        self.draw_zoom_label(canvas, view)


    def draw_distance_graph(self):
        canvas = self.distance_canvas
        canvas.delete("all")
        view = self.view_main
        screen = {v: view.to_screen(*p) for v, p in self.positions.items()}

        # translucent unit disks, drawn first so they lie underneath everything
        if self.unit_length is not None and self.positions:
            self.draw_unit_disks(canvas, list(screen.values()),
                                 self.unit_length * view.zoom)

        # Draw unit-distance indicator in the top-left corner (scaled with the zoom)
        if self.unit_length is not None:
            x, y = 30, 35
            length = self.unit_length * view.zoom

            canvas.create_line(
                x, y,
                x + length, y,
                fill="#16a34a",
                width=4
            )

            canvas.create_line(
                x, y - 6,
                x, y + 6,
                fill="#16a34a",
                width=2
            )

            canvas.create_line(
                x + length, y - 6,
                x + length, y + 6,
                fill="#16a34a",
                width=2
            )

            canvas.create_text(
                x, y + 18,
                text=self.unit_text(view),
                anchor="w",
                fill="#16a34a"
            )
        
        nodes = list(self.G.nodes())

        # Generate edges only if unit distance has been set
        if self.unit_length is not None:
            for i, u in enumerate(nodes):
                for v in nodes[i+1:]:
                    # the test is done in world units, so it does not depend on the zoom
                    wx1, wy1 = self.positions[u]
                    wx2, wy2 = self.positions[v]

                    distance = math.hypot(wx2-wx1, wy2-wy1)

                    if distance <= self.unit_length:
                        x1, y1 = screen[u]
                        x2, y2 = screen[v]
                        canvas.create_line(
                            x1, y1, x2, y2,
                            fill="#16a34a",
                            width=2
                        )

        # Draw vertices
        for node, (x, y) in screen.items():
            radius = 16

            canvas.create_oval(
                x-radius, y-radius, x+radius, y+radius,
                fill="skyblue",
                outline="black",
                width=2
            )

            canvas.create_text(
                x, y,
                text=str(node),
                font=("Arial", 10, "bold")
            )

        self.draw_zoom_label(canvas, view)

    def draw_graph(self):
        self.draw_original_graph(self.canvas)
        self.draw_distance_graph()

    def make_info_box(self, parent, column, title):
        """One titled, read-only, scrollable text column of the info bar."""
        box = ttk.LabelFrame(parent, text=title)
        box.grid(row=0, column=column, sticky="nsew", padx=2)
        text = tk.Text(box, height=7, width=10, wrap=tk.WORD,
                       font=("Courier", 9), padx=4, pady=2, state=tk.DISABLED)
        scroll = ttk.Scrollbar(box, orient=tk.VERTICAL, command=text.yview)
        text.config(yscrollcommand=scroll.set)
        scroll.pack(side=tk.RIGHT, fill=tk.Y)
        text.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)
        return text

    @staticmethod
    def set_info_text(widget, content):
        widget.config(state=tk.NORMAL)
        widget.delete("1.0", tk.END)
        widget.insert(tk.END, content)
        widget.config(state=tk.DISABLED)

    def update_structure(self):
        # same text as before, split over the three columns of the bottom bar
        self.set_info_text(self.info_vertices, f"V = {list(self.G.nodes())}")
        self.set_info_text(self.info_edges, f"E = {list(self.G.edges())}")
        self.set_info_text(self.info_adjacency, "\n".join(
            f"{node}: {list(self.G.neighbors(node))}" for node in self.G.nodes()))

        
    def refresh(self):
        # refresh() runs after structural edits (add/delete vertex or edge),
        # which make a previously computed UDG realization stale.
        if self.udg_layout is not None:
            self.udg_layout = None
            self.draw_udg_graph()
        # ...and likewise make a displayed forbidden-subgraph occurrence stale
        self.sel_vertices &= set(self.G.nodes())
        self.update_selection_label()
        if self.checked:
            self.checked = False
            self.highlight = frozenset()
            self.matches = []
            self.match_summary = "The graph was edited; run the check again."
            self.show_matches()
        self.draw_graph()
        self.update_structure()

if __name__ == "__main__":
    root = tk.Tk()
    app = GraphEditor(root)
    root.mainloop()