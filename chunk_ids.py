# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 AdiJager

"""Canonical chunk ID strings.

Using named constants instead of raw string literals makes typos visible
in the IDE and easier to grep. Chunk.X is a plain str, so it can be used
interchangeably with string literals in comparisons.
"""

from __future__ import annotations


class Chunk:
    """RIF chunk IDs as named constants."""

    # --- shape containers ---------------------------------------------
    SHPHEAD1 = "SHPHEAD1"
    SHPRAWVT = "SHPRAWVT"
    SHPPOLYS = "SHPPOLYS"
    SHPUVCRD = "SHPUVCRD"
    SHPEXTFL = "SHPEXTFL"

    # --- fragment system (parsers/fragments.py) ---------------------
    # A level carries FRAGTYPE chunks in its environment data; each one
    # names the shapes (mostly shapes without a placed object) that a
    # destructible object breaks into. A shape, in turn, may carry
    # SHPFRAGS either naming its fragment type (SHPFRGTP) or embedding
    # the fragment geometry inline as SUBSHAPE children.
    FRAGTYPE = "FRAGTYPE"
    FRGTYPDC = "FRGTYPDC"
    FRGTYPSC = "FRGTYPSC"
    FRGSOUND = "FRGSOUND"
    SHPFRAGS = "SHPFRAGS"
    SHPFRGTP = "SHPFRGTP"
    FRAGDATA = "FRAGDATA"
    FRAGLOCN = "FRAGLOCN"

    # --- morph targets (parsers/shapes.py) -----------------------------
    # A REBSHAPE may carry SHPMORPH next to its own geometry. It holds
    # SUBSHAPE children - the "morph target" meshes the game blends to
    # (doors, hatches) - plus a FRMMORPH frame list that refers to them.
    # The targets are separate geometry and the game never draws them as
    # objects of their own, so the importer skips them unless asked.
    SHPMORPH = "SHPMORPH"
    FRMMORPH = "FRMMORPH"
    SUBSHAPE = "SUBSHAPE"
    SUBSHPHD = "SUBSHPHD"

    # --- bitmaps / textures -------------------------------------------
    BMPLSTST = "BMPLSTST"
    BMPNAMES = "BMPNAMES"
    MATCHIMG = "MATCHIMG"
    CLRLOOKP = "CLRLOOKP"

    # --- object placement ---------------------------------------------
    OBJHEAD1 = "OBJHEAD1"
    RIFFNAME = "RIFFNAME"
    EXTOBJNM = "EXTOBJNM"
    OBJPRJDT = "OBJPRJDT"
    AVPSTRAT = "AVPSTRAT"
    OBINTDT = "OBINTDT"
    OBJNOTES = "OBJNOTES"
    MODFLAGS = "MODFLAGS"
    VIOBJECT = "VIOBJECT"
    VOBJPROP = "VOBJPROP"
    PARGENER = "PARGENER"
    PARGENDA = "PARGENDA"
    INDSOUND = "INDSOUND"
    AVPGENEX = "AVPGENEX"
    AVPGENNM = "AVPGENNM"
    GENEXSET = "GENEXSET"
    PLOBJLIT = "PLOBJLIT"
    SHPCENTR = "SHPCENTR"
    SHPFNAME = "SHPFNAME"
    SHBMPNAM = "SHBMPNAM"
    RIFCHILD = "RIFCHILD"
    RIFVERIN = "RIFVERIN"
    SHPPCINF = "SHPPCINF"
    SHPVNORM = "SHPVNORM"
    SHPPNORM = "SHPPNORM"
    TEXTANIM = "TEXTANIM"
    SHPMRGDT = "SHPMRGDT"
    FRMMORPH = "FRMMORPH"
    MODACOUS = "MODACOUS"
    AIMODSLA = "AIMODSLA"
    AIMODMAS = "AIMODMAS"
    ALTLOCAT = "ALTLOCAT"

    # --- markers ------------------------------------------------------
    DUMOBJDT = "DUMOBJDT"
    DUMOBJTX = "DUMOBJTX"
    PLACHIDT = "PLACHIDT"
    PLHISEQU = "PLHISEQU"
    SPECLOBJ = "SPECLOBJ"
    AVPGENER = "AVPGENER"
    SOUNDOB2 = "SOUNDOB2"
    AVPSTART = "AVPSTART"
    CAMORIGN = "CAMORIGN"
    AVPPATH2 = "AVPPATH2"

    # --- AI navigation (parsers/waypoints.py) --------------------------
    # One WAYPOINT chunk per AI module, stored inside that module's
    # MODULEDT chunk (REBINFF2 > RBOBJECT > MODULEDT > WAYPOINT). The
    # ground volumes in the same list were superseded by AVPPATH2 and
    # are not imported. R6WAYPNT (R6_Waypoint_Chunk in wpchunk.cpp) is
    # the level-wide variant; it does not occur in any shipped RIF.
    MODULEDT = "MODULEDT"
    WAYPOINT = "WAYPOINT"
    R6WAYPNT = "R6WAYPNT"

    # --- environment ---------------------------------------------------
    # ENVSDSCL carries one double: the level's own scale. The game multiplies
    # its global scale by it when it places the level (Projload.cpp,
    # set_local_scale), so the importer applies the same product.
    ENVSDSCL  = "ENVSDSCL"
    # Level-environment singletons (REBENVDT children unless noted);
    # layouts in parsers/markers.py. GAMEMODE is a container whose
    # GMODHEAD header carries the mode data.
    AMBIENCE  = "AMBIENCE"    # LIGHTSET child: i32 ambience value
    LTSETHDR  = "LTSETHDR"    # LIGHTSET header: 8-char light set name + pad
    SOUNDDIR  = "SOUNDDIR"    # sound directory path string
    AVPENVIR  = "AVPENVIR"    # sky colour + predator loadout settings
    GLOGENDC  = "GLOGENDC"    # global generator (NPC spawn) settings
    ENVACOUS  = "ENVACOUS"    # environment acoustics (index/reverb)
    RANTEXID  = "RANTEXID"    # random texture id set
    ENVPALET  = "ENVPALET"    # environment palette header (bulk RGB follows)
    ENVTXLIT  = "ENVTXLIT"    # TLT table header (bulk table follows)
    TLTCONFG  = "TLTCONFG"    # TLT palette configuration (GAMEMODE child)
    GAMEMODE  = "GAMEMODE"    # game-mode container
    GMODHEAD  = "GMODHEAD"    # game-mode header (GAMEMODE child)
    SETPALST  = "SETPALST"    # preset palette store header (GAMEMODE child)
    AVPDECAL  = "AVPDECAL"    # pre-placed decals (SPECLOBJ child)
    SOUNDEXD  = "SOUNDEXD"    # sound-object extra data (SPECLOBJ child)
    SOUNDNAM  = "SOUNDNAM"    # extra-data sound name (SOUNDEXD child)

    # --- lights / animation -------------------------------------------
    LIGHTSET  = "LIGHTSET"
    STDLIGHT  = "STDLIGHT"

    # --- character hierarchy / animation (avp_huds/hnpc*.rif) ---------
    # Character RIFs store a skeletal hierarchy as OBJCHIER containers
    # (recursive) with OBJHIERD leaves (parent_idx + name). OBHIERNM at
    # the root holds the human-readable skeleton name. NOTE: OBHIERNM
    # is 8 chars, no "J" after OB.
    OBJCHIER  = "OBJCHIER"
    OBJHIERD  = "OBJHIERD"
    OBHIERNM  = "OBHIERNM"

    # Compact animation format: one chunk holds ALL sequences + frames
    # for a single body-part object. See animobs.cpp.
    OBANALLS  = "OBANALLS"

    # Extended per-sequence animation format. Same data as OBANALLS but
    # split into one OBANSEQC per sequence, each with its own header
    # and per-frame chunks. Not parsed by the importer (OBANALLS is
    # enough); listed here so hex-dump diagnostics do not flag them as
    # unknown.
    OBANSEQS  = "OBANSEQS"
    OBANSEQC  = "OBANSEQC"
    OBASEQHD  = "OBASEQHD"
    OBASEQFR  = "OBASEQFR"
    OBASEQTM  = "OBASEQTM"
    OBASEQSP  = "OBASEQSP"
    OBASEQFL  = "OBASEQFL"

    # --- level animation (avp_rifs/*.rif) -----------------------------
    # Door / rotator / elevator system. Completely separate from
    # character animation; no source code available. The chunk ID is
    # OBJTRAK2 (no "C"). Payload layout is parsed in
    # parsers/level_track.py; see scan.py _scan_tracks for the
    # collection step.
    OBJTRAK2  = "OBJTRAK2"
    TRAKSOUN  = "TRAKSOUN"
    VIOBJECT  = "VIOBJECT"
    VOBJPROP  = "VOBJPROP"
    ADJMDLEP  = "ADJMDLEP"
    VMDARRAY  = "VMDARRAY"


# Byte-stream magics
RIF_MAGIC  = b"REBCRIF1"
INFF_MAGIC = b"REBINFF2"