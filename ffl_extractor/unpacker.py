# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 AdiJager

"""Recursive RFFL unpacker. Walks nested archives, extracts ILBM/PNG.

`extract_all` is the entry point called from the bridge. It iterates
`*.ffl` in a directory (skipping Snd*.ffl when skip_snd=True), reads
each archive into memory, and calls `unpack_rffl_recursive`. Progress
is reported through an optional callback so the caller can log per
file without this module depending on the UI.

Non-RFFL archives (e.g. common.ffl, which wraps raw WAV files rather
than RFFL sub-archives) are reported with a note so the user knows
they were seen and skipped deliberately, not silently dropped.
"""

from __future__ import annotations

import os
from typing import Callable

from ..utils import log
from .rffl import parse_rffl
from .ilbm import (
    find_iff_start, parse_ilbm_at,
    decode_ilbm_body, ilbm_to_rgba,
    _MASK_TRANSPARENT,
)
from .png_writer import png_way_up, save_png


ProgressCb = Callable[[int, int, str], None]


def extract_all(ffl_dir: str, out_dir: str, *,
                skip_snd: bool = True,
                max_depth: int = 5,
                progress_cb: ProgressCb | None = None) -> dict:
    """Extract every .ffl under ffl_dir into out_dir; return stats."""
    files = _archives(ffl_dir, skip_snd)

    os.makedirs(out_dir, exist_ok=True)
    stats = {"archives": 0, "png": 0, "unknown": 0, "nested": 0}
    seen: set[int] = set()
    total = len(files)

    for i, fname in enumerate(files, 1):
        if progress_cb is not None:
            progress_cb(i, total, fname)
        fpath = os.path.join(ffl_dir, fname)
        try:
            with open(fpath, "rb") as f:
                data = f.read()
        except OSError as e:
            log.warning(f"FFL read failed: {fname}: {e}")
            continue

        sub = unpack_rffl_recursive(data, out_dir, depth=0,
                                    max_depth=max_depth, seen=seen)
        stats["archives"] += 1
        stats["png"] += sub["png"]
        stats["unknown"] += sub["unknown"]
        stats["nested"] += sub["rffl"]

        note = ""
        if sub["png"] == 0 and sub["unknown"] == 0 and sub["rffl"] == 0:
            note = " (not an RFFL archive - skipped)"
        log.info(f"  [{i}/{total}] {fname}: {sub['png']} PNG, "
                 f"{sub['unknown']} unknown, {sub['rffl']} nested "
                 f"RFFL{note}")

    return stats


def unpacked_way_up(ffl_dir: str, out_dir: str, *,
                    skip_snd: bool = True,
                    max_depth: int = 5,
                    sample: int = 3) -> str:
    """Return how the pictures already in out_dir are held.

    "upside down" as soon as one picture is, "upright" when the ones looked
    at are, "" when none can tell. Each is compared with the archive it came
    from, so the answer does not depend on who unpacked the folder: an older
    version wrote every picture upside down, and BlendAvP shares the folder
    and wrote them upright.

    Up to `sample` pictures are taken from the start of the archives and as
    many from their end, so a folder that was only half put right is found
    wherever the work stopped.
    """
    names = _archives(ffl_dir, skip_snd)
    upright = 0
    for from_the_end in (False, True):
        found = 0
        seen: set[int] = set()
        for fname in names[::-1] if from_the_end else names:
            pictures = _archive_pictures(ffl_dir, fname, out_dir,
                                         max_depth, seen)
            if from_the_end:
                pictures = reversed(list(pictures))
            for png_path, ilbm in pictures:
                if not os.path.isfile(png_path):
                    continue
                way = png_way_up(png_path, _rgba(ilbm),
                                 ilbm.bmhd.width, ilbm.bmhd.height)
                if way == "upside down":
                    return way
                if way == "upright":
                    found += 1
                    if found >= sample:
                        break
            if found >= sample:
                break
        upright += found
    return "upright" if upright else ""


def put_right(ffl_dir: str, out_dir: str, *,
              skip_snd: bool = True,
              max_depth: int = 5,
              progress_cb: ProgressCb | None = None) -> dict:
    """Write again the pictures in out_dir that are upside down or missing.

    Every other file stays as it is. That includes one that is not the
    archive's picture at all, which somebody may have painted over: it is
    counted under "left", since it may still be upside down.

    When the archives hold a name more than once, the file is judged by the
    last picture of that name, which is the one a fresh unpack leaves.

    Returns {"written", "kept", "left"}.
    """
    stats = {"written": 0, "kept": 0, "left": 0}
    names = _archives(ffl_dir, skip_snd)

    def pictures(report: bool):
        seen: set[int] = set()
        for i, fname in enumerate(names, 1):
            if report and progress_cb is not None:
                progress_cb(i, len(names), fname)
            yield from _archive_pictures(ffl_dir, fname, out_dir,
                                         max_depth, seen)

    last = {os.path.normcase(png_path): at
            for at, (png_path, _ilbm) in enumerate(pictures(False))}
    for at, (png_path, ilbm) in enumerate(pictures(True)):
        if last[os.path.normcase(png_path)] == at:
            rgba = _rgba(ilbm)
            width, height = ilbm.bmhd.width, ilbm.bmhd.height
            way = (png_way_up(png_path, rgba, width, height)
                   if os.path.isfile(png_path) else "missing")
            if way in ("missing", "upside down"):
                if save_png(png_path, rgba, width, height):
                    stats["written"] += 1
            elif way:
                stats["kept"] += 1
            else:
                stats["left"] += 1
    return stats


def _archive_pictures(ffl_dir: str, fname: str, out_dir: str,
                      max_depth: int, seen: set[int]):
    """Yield `(png path, picture)` for one archive file of a folder."""
    try:
        with open(os.path.join(ffl_dir, fname), "rb") as f:
            data = f.read()
    except OSError as e:
        log.warning(f"FFL read failed: {fname}: {e}")
        return
    yield from _pictures(data, out_dir, 0, max_depth, seen,
                         {"unknown": 0, "rffl": 0})


def unpack_rffl_recursive(data: bytes, out_dir: str, *,
                          depth: int = 0,
                          max_depth: int = 5,
                          seen: set[int] | None = None) -> dict:
    """Unpack one RFFL buffer recursively; return per-call stats."""
    stats = {"png": 0, "unknown": 0, "rffl": 0}
    for png_path, ilbm in _pictures(data, out_dir, depth, max_depth,
                                    set() if seen is None else seen, stats):
        if save_png(png_path, _rgba(ilbm),
                    ilbm.bmhd.width, ilbm.bmhd.height):
            stats["png"] += 1
        else:
            stats["unknown"] += 1
    return stats


def _pictures(data: bytes, out_dir: str, depth: int, max_depth: int,
              seen: set[int], stats: dict, nested: bool = False):
    """Yield `(png path, picture)` for every picture in one RFFL buffer,
    the archives inside it included.

    `stats` counts what is not a picture: "unknown" entries at any depth,
    and under "rffl" the archives directly inside this buffer.
    """
    if depth > max_depth:
        return

    archive = parse_rffl(data)
    if archive is None:
        return

    # Cheap cycle guard: (num_files, dir_len, data_size, first bytes).
    sig = hash((
        archive.num_files,
        archive.dir_len,
        len(data),
        data[:64],
    ))
    if sig in seen:
        return
    seen.add(sig)

    data_start = archive.data_start

    for entry in archive.entries:
        off = data_start + entry.offset
        ln = entry.length
        if off + ln > len(data):
            continue
        raw = data[off:off + ln]

        if raw[:4] == b"RFFL":
            if not nested:
                stats["rffl"] += 1
            rel = _safe_relpath(entry.name)
            sub_dir = os.path.join(out_dir, os.path.dirname(rel)) or out_dir
            yield from _pictures(raw, sub_dir, depth + 1, max_depth, seen,
                                 stats, nested=True)
            continue

        iff_off = find_iff_start(raw)
        if iff_off < 0:
            stats["unknown"] += 1
            continue

        ilbm = parse_ilbm_at(raw, iff_off)
        if ilbm is None:
            stats["unknown"] += 1
            continue

        rel = _safe_relpath(entry.name)
        base = os.path.splitext(rel)[0]
        yield os.path.join(out_dir, base + ".png"), ilbm


def _rgba(ilbm) -> bytes:
    """Return a picture as RGBA bytes, top row first."""
    bmhd = ilbm.bmhd
    rows = decode_ilbm_body(ilbm.body, bmhd)
    transp = (bmhd.transp_col
              if bmhd.masking == _MASK_TRANSPARENT else None)
    return ilbm_to_rgba(rows, ilbm.palette, bmhd.width, bmhd.height,
                        transparent_index=transp)


def _archives(ffl_dir: str, skip_snd: bool) -> list[str]:
    """Return the names of the .ffl archives in a folder, in order."""
    files = sorted(
        f for f in os.listdir(ffl_dir) if f.lower().endswith(".ffl")
    )
    if skip_snd:
        files = [f for f in files if not f.lower().startswith("snd")]
    return files


def _safe_relpath(name: str) -> str:
    """Normalise a stored path: forward slashes, no leading or '..'."""
    name = name.replace("\\", "/").lstrip("/")
    parts = [p for p in name.split("/") if p and p != ".."]
    return "/".join(parts) if parts else "unnamed"