# AvP RIF Importer

Blender add-on that imports models, levels, characters, textures and
animations from **Aliens vs Predator (1999, Rebellion)** into a
Blender scene. Materials are set up for Eevee by default.

![Meat Factory level imported into Blender](docs/rif_geometry.jpg)

---

## Features

- **Geometry** — static meshes with UVs, per-shape materials, correct
  pivots, and the level's own scale (`ENVSDSCL`) applied as the game does.
- **Textures** — loaded from the game's archives, with palette
  tinting for untextured polygons. Materials are named by the texture's
  game-side RIM path (`Common\Lights.RIM`), so importing a level again
  reuses them instead of creating duplicates.
- **Lighting** — point and spot lights placed per level.
- **Level animations** — doors, lifts, moving platforms, rotating
  fans.
- **Character animations** — one mesh per bone, parented into the
  skeleton hierarchy, with per-sequence NLA tracks. There is no armature,
  so a character cannot be posed in Pose Mode.
- **Level data** — spawn points, camera origins, AI paths, waypoints,
  sound emitters, and other markers.
- **Morph targets** — optional (off by default) import of the alternate
  geometry the game blends morphing doors and hatches to.
- **Fragments** — the debris destructible objects break into: fragment
  resources referenced by name (`FRAGTYPE`) and inline fragment geometry
  (`SHPFRAGS`) of placed shapes, imported into a dedicated `Fragments`
  collection. Other named shapes without a placed object (ammo, pickups,
  weapons) land in `OrphanResources`.
- **Switches and kill zones** — optional (off by default) import of
  switch objects (placed meshes routed to a `Switches` subcollection
  with their strategy properties, virtual switches as empties, area
  switches as trigger-volume boxes) and death volumes as boxes in a
  dedicated `KillZones` collection. Virtual message, mission-objective
  and self-destruct objects land in `Objectives` (also off by default).

---

## Requirements

- **Blender 4.2 or newer.**
- **Aliens vs Predator (1999) game files.** Shape geometry is stored
  inline in every `.RIF` file (that is also what the game renders), so
  no additional `shape_rifs/` directory is needed.
- **A `fastfile/` directory** (part of the standard game install) if
  you want textures to be extracted from the FFL archives.

The importer locates these folders automatically by scanning
directories near the `.RIF` file you open, so keeping them in the
game's default layout is enough — no manual path configuration is
required.

---

## Installation

### Blender 4.2+ (Extensions platform)

Once the add-on is listed on
[extensions.blender.org](https://extensions.blender.org/), it can be
installed from Blender:

1. Open **Edit → Preferences → Get Extensions**.
2. Search for **Aliens vs Predator RIF Importer**.
3. Click **Install**.

### Blender 4.2 – 5.x (manual ZIP)

1. Download `avp_rif_importer.zip` from the
   [latest release](https://github.com/AdiJager/BlendRIF/releases).
2. Open **Edit → Preferences → Add-ons**.
3. Click **Install from Disk…** and select the ZIP.
4. Enable the checkbox next to **Aliens vs Predator RIF Importer**.

If you are upgrading from an earlier version, remove the old add-on
first and restart Blender — reinstalling the ZIP alone is not enough
because Blender keeps the previous module in memory until restart.

---

## Usage

1. **File → Import → Aliens vs Predator RIF (.rif)**.
2. Pick a `.RIF` file. The importer locates the game's asset folders
   automatically from directories near the file.
3. Pick a preset or tweak the options (see below).
4. Click **Import**.

Imported objects land in a `<filename>_<tag>` collection tree
(`geometry`, `empties`, `lights`, `animations`, optionally
`Fragments`, `OrphanResources` and `Objectives`), so different imports
stay separated.
For level imports the `Geometry` collection is split into nested
`Modules` (level architecture), `Doors` (morphing door/hatch shapes),
`Pickups` (weapons, ammo and items), `Switches` (switch objects, when
Import Switches is on) and `Shapes` (everything else placed);
character imports keep their bones directly in `Geometry`. Death
volumes land in a separate top-level `KillZones` collection.

For character animations, the default sequence is unmuted on every
bone — switch between sequences in the NLA editor to preview the rest.

### Options

**Preset** — a quick configuration bundle. **Default** imports
everything; **Fast** imports geometry only; **Debug** disables
smoothing and pivot fixes and marks unresolved references. Presets
overwrite the individual settings below; you can still tweak them
afterwards.

**Geometry**
- **Scale World** — global scale for the imported scene. The default
  `0.001` gives a near-real-world size. A level's own scale (`ENVSDSCL`)
  multiplies it, as the game does.
- **Pivot Mode** — where the object origin sits. `Game pivot` (default)
  keeps vertices in local space and takes origin/rotation from
  `OBJHEAD1`, exactly the pivot the game renders around. The legacy
  modes (`Rotated only`, `None`, `All`) bake the world transform into
  the vertices and place the origin at the bounding-box center or the
  world origin — kept for compatibility and debugging.
- **Unplaced shapes** — shapes without an `OBJHEAD1` are not placed
  objects: fragment resources and other named shapes (ammo, pickups,
  weapons) are imported unplaced into the `Fragments` /
  `OrphanResources` collections, and nameless shapes — which the game
  can never reach — are skipped.
- **Auto Smooth** — apply smooth shading to imported meshes with the
  given hard-edge angle.

**Materials**
- **Import Materials** — master toggle for all texture and material
  work. Turn off for a fast geometry-only pass.
- **Use MATCHIMG** — apply the game's built-in texture substitution
  rules.
- **Use CLRLOOKP** — use the game's color palette to tint polygons
  that have no texture. Without this they fall back to magenta.
- **Backface Culling** — match the game's renderer, which hides
  designer geometry that is invisible in-game. Turn off to inspect
  that geometry in Blender.
- **Extract FFL** — unpack textures from the game's FFL archives
  before importing. Disabled automatically when Import Materials is
  off.

Textures are resolved by the path stored in the RIF, so two textures
that share a file name (the game reuses `lights.rim` and friends across
levels) stay distinct. A material is named after the texture's logical
RIM path — `Common\Lights.RIM` — and records it in `RIM_PATH` (the
property BlendAvP writes) and in `avp_tex_path`. Before creating a
material the importer looks for one already bound to the same texture, so
importing a level twice, or into a `.blend` that already holds BlendAvP's
texture library, adds no duplicates. The import summary reports how many
references resolved by path, by a unique file name, ambiguously, or not at
all.

**Data** — one toggle per data type: attachment points, placed-
object hierarchy, dynamic spawn points, sound emitters, player
starts, camera origins, AI patrol paths, waypoints, morph targets and
lights. A patrol path is imported as a curve through the world
positions of the AI modules it names (a path is a list of modules,
not of coordinates), with the module indices and point flags kept as
`avp_*` properties.
**Import Waypoints** is off by default: it adds the Alien AI
navigation volumes of a level, one cube empty per volume, sized to
the volume and carrying its links to neighbouring volumes as
`avp_wp_link_*` properties. A level holds hundreds of them, so they
are opt-in.
**Import Morph** is off by default too: it adds the morph-target
geometry of shapes that morph (doors, hatches, the xenoborg room),
placed like the parent shape and grouped in a dedicated
`<level>_Morphs` collection so they stay apart from the level
geometry.
**Import Fragments** (off by default) adds the inline fragment geometry
(`SHPFRAGS` sub-shapes) of placed shapes, placed like the parent shape
into `<level>_Fragments`. Fragment resources referenced by name and
other named unplaced shapes are imported regardless of this toggle.
**Import Switches** and **Import Kill Zones** (both off by default) add
switch objects and death volumes: placed switch meshes are routed to
`<level>_Geometry/Switches` with their strategy properties (`avp_switch_*`),
virtual switches become empties (area switches as trigger-volume boxes),
and death volumes become boxes in `<level>_KillZones`. With either
option off, its objects and properties are skipped entirely.
**Import Objectives** (off by default) adds the remaining virtual
objects — text messages, mission objectives and self-destruct timers —
as empties in `<level>_Objectives` with their strategy properties.
**Import Alt. Locations** (off by default) additionally creates empties
at every alternate-location position (`ALTLOCAT`) of placed objects
and generators in a `<level>_AltLocations` collection.
Imported objects carry their source data as `avp_*` custom properties
(tags, ids, flags, ranges, link lists, volumes and similar). Vector-like
values (bounding boxes, extents, ids) are stored as numeric arrays.

**Animation**
- **Animate Level Tracks** — animated objects as NLA strips.
- **FPS** — animation playback rate. The default `60` matches the
  game's native tick.
- **Animate Characters** — bake character animation sequences as NLA
  tracks per bone.
- **Sequences per Bone** — cap how many sequences are baked per
  bone. `0` bakes everything, which can produce hundreds of tracks
  on large characters.

**Debug**
- **Diagnostic Mode** — parse and log the file without creating any
  Blender data.

### Example: importing a level

    File > Import > Aliens vs Predator RIF (.rif)
      -> D:\...\Aliens versus Predator Classic\avp_rifs\Lockdown4.RIF
    Preset: Default
    Import

Result: geometry collection, marker empties, lights, NLA tracks for
moving objects, textures loaded from the game's FFL archives
(extracted on the first import, reused afterwards).

![Corridor level with lights and textures](docs/rif_lighting.jpg)

### Example: importing a character

    File > Import > Aliens vs Predator RIF (.rif)
      -> D:\...\Aliens versus Predator Classic\avp_huds\hnpc_civvie.RIF
    Preset: Default
    Import

Result: the skeleton as a parented mesh per bone, with NLA tracks per
animation sequence (the bones are objects, not an armature). The default
sequence is unmuted on every bone; other sequences can be previewed via
the NLA editor.

![Character import with per-sequence NLA tracks](docs/rif_charanim.png)

---

## Limitations

- **Import only.** There is no export back to `.RIF`.
- **Character animations are baked.** The NLA tracks are independent
  of a source action; editing them by hand is possible but not
  supported.
- **No armature.** A character's bones are mesh objects in a parented
  hierarchy, not an armature: there is no Pose Mode and no rig to retarget.
- **Not imported:** animated UVs, module streaming, vertex tint,
  and sprites.
- **Tested on Blender 5.3.** The add-on targets 4.2 or newer; older
  versions are untested.

---

## Diagnostic tools

The legacy ZIP ships a `tools/` folder with standalone dump scripts
(`dump_chunks.py`, `dump_char_chunks.py`). They are meant to be pasted
into Blender's Scripting workspace and run there — useful when
inspecting unfamiliar RIF files or debugging an import. They are
never imported by the add-on itself and have no effect on startup
cost or behaviour.

---

## Credits

- **AdiJager** — author; design, RIF format research, extensive
  testing against AvP Classic (1999) assets.
- **DeepSeek** — pair-programming assistant across the parser, mesh
  pipeline, character animation and packaging layers.
- **The AvP (1999) developers** — for publishing the original source
  code, which made format reverse-engineering viable.
- Built with the Blender Python API. No external dependencies.

---

## License

GPL-3.0-or-later. See [LICENSE](LICENSE).
