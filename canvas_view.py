"""
canvas_view.py -- zoom / pan transform between "world" and "screen" coordinates.

    screen = world * zoom + (pan_x, pan_y)

World coordinates are what the editor stores (vertex positions, unit distance).
Zooming and panning only change this transform, never the graph. No tkinter here.
"""

MIN_ZOOM = 0.1
MAX_ZOOM = 10.0
WHEEL_STEP = 1.1          # zoom factor per mouse-wheel notch


class View:
    def __init__(self):
        self.zoom = 1.0
        self.pan_x = 0.0
        self.pan_y = 0.0

    def reset(self):
        self.zoom, self.pan_x, self.pan_y = 1.0, 0.0, 0.0

    def to_screen(self, x, y):
        return x * self.zoom + self.pan_x, y * self.zoom + self.pan_y

    def to_world(self, sx, sy):
        return (sx - self.pan_x) / self.zoom, (sy - self.pan_y) / self.zoom

    def zoom_at(self, sx, sy, factor):
        """Zoom by `factor` keeping the world point under screen point (sx, sy)
        exactly where it is (so zooming centres on the mouse pointer)."""
        new_zoom = min(MAX_ZOOM, max(MIN_ZOOM, self.zoom * factor))
        real = new_zoom / self.zoom
        self.pan_x = sx - (sx - self.pan_x) * real
        self.pan_y = sy - (sy - self.pan_y) * real
        self.zoom = new_zoom

    def pan_by(self, dx, dy):
        self.pan_x += dx
        self.pan_y += dy

    def center_world_origin(self, width, height, top_margin=0):
        """Zoom 100% with world (0, 0) in the middle of a width x height canvas
        (below `top_margin` pixels)."""
        self.zoom = 1.0
        self.pan_x = width / 2.0
        self.pan_y = top_margin + (height - top_margin) / 2.0
