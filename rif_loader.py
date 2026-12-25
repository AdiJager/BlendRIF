# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 AdiJager

"""Top-level RIF loading: raw buffer -> decompressed chunk stream.

Geometry always comes from the RIF being imported: every REBSHAPE carries
its geometry inline, and the game runtime renders exactly that copy
(Shape_External_File_Chunk::post_input_processing only fetches the
external file in the cencon/InterfaceEngine editor builds). There is
deliberately no external-RIF resolution here any more; SHPEXTFL is only
parsed for its local bitmap table (parsers.shapes.parse_shpextfl).
"""

from __future__ import annotations

from .huffman import decompress_rif
from .chunks import parse_chunks, ShapeGroup
from .chunk_ids import RIF_MAGIC, INFF_MAGIC
from .utils import log


def load_rif_auto(raw: bytes, verbose: bool = False) -> bytes | None:
    """Decompress a RIF buffer; returns the decoded chunk stream or None."""
    if len(raw) < 12:
        return None
    if raw.startswith(RIF_MAGIC):
        if verbose:
            log.info("    Format: REBCRIF1")
        try:
            dec = decompress_rif(raw)
        except ValueError as e:
            log.error(f"    Huffman error: {e}")
            return None
        if dec is None or len(dec) < 12:
            log.warning("    decompressed stream is empty "
                        f"({0 if dec is None else len(dec)} bytes)")
            return None
        if parse_chunks(dec) is None:
            log.warning("    top-level chunk stream did not parse cleanly.")
        return dec
    elif raw.startswith(INFF_MAGIC):
        if verbose:
            log.info("    Format: REBINFF2")
        return raw
    else:
        # Allow a REBINFF2 payload to be embedded at some offset.
        idx = raw.find(INFF_MAGIC)
        if idx >= 0:
            if verbose:
                log.info(f"    Format: REBINFF2 @ {idx}")
            return raw[idx:]
        return None


def count_verts(shape: ShapeGroup) -> int:
    """Number of vertices in a ShapeGroup, or 0 if there is no SHPRAWVT."""
    if shape.raw_verts is None:
        return 0
    return len(shape.raw_verts) // 12
