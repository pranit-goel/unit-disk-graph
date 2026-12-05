"""
disk_render.py -- translucent, overlap-darkening disks for a Tk canvas.

Tk canvas items have no alpha channel, so instead of drawing ovals we build one
small tkinter.PhotoImage in which every pixel is shaded by how many disks cover
it: with per-disk opacity a, a pixel covered by k disks gets
        colour = white * (1 - a)**k  +  disk_colour * (1 - (1 - a)**k)
i.e. one disk gives a light tint, and every further overlap makes it darker.

Only the standard library is used (no Pillow / numpy), and this module has no
tkinter import: it just produces the data string that PhotoImage.put() takes,
so the geometry can be tested without a display.
"""

import math

DEFAULT_RGB = (22, 163, 74)     # same green as the unit-distance bar (#16a34a)
DEFAULT_ALPHA = 0.22            # opacity of ONE disk


def palette(max_count, rgb=DEFAULT_RGB, alpha=DEFAULT_ALPHA):
    """Hex colour for 0 .. max_count overlapping disks (0 = background white)."""
    colors = []
    for k in range(max_count + 1):
        keep = (1.0 - alpha) ** k                  # share of white left after k layers
        colors.append("#%02x%02x%02x" % tuple(
            int(round(255 * keep + c * (1.0 - keep))) for c in rgb))
    return colors


def coverage(centers, radius, width, height, scale=2):
    """How many disks cover each pixel block.

    The canvas is sampled on a grid of scale x scale blocks (the caller zooms
    the image back up), judged at each block's centre.
    Returns (W, H, rows, max_count) where rows[j] is a list of runs
    (count, length) covering the W blocks of row j from left to right.
    """
    W = (width + scale - 1) // scale
    H = (height + scale - 1) // scale
    r = radius / float(scale)

    events = {}                                    # row -> [(x, +1/-1), ...]
    if r > 0:
        for cx, cy in centers:
            gx, gy = cx / scale, cy / scale
            j_lo = max(0, int(math.ceil(gy - r - 0.5)))
            j_hi = min(H - 1, int(math.floor(gy + r - 0.5)))
            for j in range(j_lo, j_hi + 1):
                dy = (j + 0.5) - gy
                half = math.sqrt(max(0.0, r * r - dy * dy))
                i_lo = max(0, int(math.ceil(gx - half - 0.5)))
                i_hi = min(W - 1, int(math.floor(gx + half - 0.5)))
                if i_lo <= i_hi:
                    row = events.setdefault(j, [])
                    row.append((i_lo, 1))
                    row.append((i_hi + 1, -1))

    rows, max_count = [], 0
    for j in range(H):
        ev = events.get(j)
        if not ev:
            rows.append([(0, W)])
            continue
        ev.sort()
        runs, pos, count = [], 0, 0
        for x, delta in ev:
            if x > pos:
                runs.append((count, x - pos))
                pos = x
            count += delta
            if count > max_count:
                max_count = count
        if pos < W:
            runs.append((count, W - pos))
        rows.append(runs)
    return W, H, rows, max_count


def photo_data(centers, radius, width, height, scale=2,
               rgb=DEFAULT_RGB, alpha=DEFAULT_ALPHA):
    """Everything needed to build the image.
    Returns (W, H, data) where data is the string for PhotoImage.put(data,
    to=(0, 0)): a Tcl list of rows, each row a list of '#rrggbb' colours.
    Zoom the finished W x H image by `scale` to cover width x height."""
    W, H, rows, max_count = coverage(centers, radius, width, height, scale)
    colors = palette(max_count, rgb, alpha)

    blank = " ".join([colors[0]] * W)
    parts = []
    for runs in rows:
        if len(runs) == 1 and runs[0][0] == 0:
            parts.append("{" + blank + "}")
        else:
            parts.append("{" + " ".join(
                " ".join([colors[count]] * length) for count, length in runs) + "}")
    return W, H, " ".join(parts)
