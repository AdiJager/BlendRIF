# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 AdiJager

"""PNG writer that uses only Blender's image API.

The AvP RIF Importer stays self-contained: no PIL, no numpy, no
external tools. Images are created in bpy.data, filled via
foreach_set() for speed, saved, and removed in a finally block.

Row order: a picture comes in with its top row first, as ILBM has it.
Blender's Image.pixels starts with the bottom row, so the rows are
handed over in reverse. Older versions did not, and wrote every PNG
upside down; `png_way_up` tells such a file from a right one.
"""

from __future__ import annotations

import os

import bpy

from ..utils import log


def save_png(path: str, rgba_bytes: bytes, width: int, height: int) -> bool:
    """Save RGBA bytes as a PNG via bpy.data.images. True on success."""
    if width <= 0 or height <= 0:
        log.warning(f"PNG save skipped: invalid size {width}x{height}")
        return False
    expected = width * height * 4
    if len(rgba_bytes) != expected:
        log.warning(f"PNG save skipped: expected {expected} bytes, "
                    f"got {len(rgba_bytes)}")
        return False

    parent = os.path.dirname(path)
    if parent:
        os.makedirs(parent, exist_ok=True)

    img = None
    try:
        img = bpy.data.images.new("_tmp_ffl", width=width, height=height,
                                  alpha=True)
        # Blender's buffer starts with the bottom row, the picture with
        # the top one. Convert 0..255 -> 0.0..1.0 on the way.
        stride = width * 4
        pixels = [b / 255.0
                  for top in range(expected - stride, -1, -stride)
                  for b in rgba_bytes[top:top + stride]]
        img.pixels.foreach_set(pixels)
        img.filepath_raw = path
        img.file_format = 'PNG'
        img.save()
        return True
    except Exception as e:
        log.warning(f"PNG save failed for {path}: {e}")
        return False
    finally:
        if img is not None:
            try:
                bpy.data.images.remove(img)
            except Exception:
                pass

def png_way_up(path: str, rgba_bytes: bytes, width: int, height: int) -> str:
    """Return how a saved PNG holds a picture.

    `rgba_bytes` is the picture with its top row first. The answer is
    "upright", "upside down", "same both ways" for a picture that reads
    alike from top and bottom, or "" when the file is not this picture at
    all: it does not load, has another size, or shows something else, as a
    picture somebody has painted over does.

    Only the colours of the solid pixels are compared. Which pixels are
    see-through is not, so a file changed in that alone counts as unchanged.
    """
    stride = width * 4
    if width <= 0 or height <= 0 or len(rgba_bytes) != stride * height:
        return ""
    img = None
    try:
        img = bpy.data.images.load(path, check_existing=False)
        if tuple(img.size) != (width, height):
            return ""
        floats = [0.0] * (stride * height)
        img.pixels.foreach_get(floats)
    except Exception:
        return ""
    finally:
        if img is not None:
            try:
                bpy.data.images.remove(img)
            except Exception:
                pass
    saved = bytes(min(255, int(value * 255.0 + 0.5)) for value in floats)

    upright = upside_down = True
    for row in range(height):
        given = rgba_bytes[row * stride:(row + 1) * stride]
        # Blender counts its rows from the bottom.
        below = (height - 1 - row) * stride
        upright = upright and _same_row(given, saved[below:below + stride])
        upside_down = upside_down and _same_row(
            given, saved[row * stride:(row + 1) * stride])
        if not upright and not upside_down:
            return ""
    if upright and upside_down:
        return "same both ways"
    return "upright" if upright else "upside down"


def _same_row(given: bytes, saved: bytes) -> bool:
    """True when a saved row shows the given one. See-through pixels have
    no colour to compare."""
    if given == saved:
        return True
    return all(given[at + 3] == 0
               or abs(given[at + part] - saved[at + part]) <= 1
               for at in range(0, len(given), 4) for part in range(3))
