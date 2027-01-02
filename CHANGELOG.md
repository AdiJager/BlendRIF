# Changelog

All notable changes to AvP RIF Importer are documented in this file.
The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/),
and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [Unreleased]

### Changed

- **Import options layout.** Import Normals and Import Decals now
  sit in the Geometry section of the import panel.

### Fixed

- **Spot lights follow the omni flag.** Lights are now classified
  by the engine omni flag instead of the spread value range, and
  the spot cone width converts the stored half-angle (4096 units
  per turn) to Blender's whole-cone angle. 261 retail lights that
  opened as omni now open as spots with their proper cones.

### Added

- **Baked morph animation.** Placed parents now animate through
  their morph targets along the `FRMMORPH` segments (shape keys
  from the target geometry, segment timing from the stored
  speed), gated by the new **Bake Morphs** option (Animation
  section, on by default). Morph targets remain available as
  reference meshes with Import Morph, and the segment data is
  always recorded as `avp_morph_*` properties on the parent.
- **Spotlight orientation.** Spot lights (STDLIGHT with a spread
  below 360 degrees) now keep the orientation stored in the file:
  their objects are rotated to match the retail direction.
- **Hierarchical character sequences.** Bones whose animation is
  stored as `OBANSEQS` hierarchies are now parsed (frames ordered
  by their reference numbers) and baked like `OBANALLS` ones;
  the compact format keeps priority when both are present.

## [1.9.0] - 2027-01-01

### Added

- **Source normals.** Meshes now use the normals stored in the
  file (`SHPVNORM` per-vertex, `SHPPNORM` per-polygon) as custom
  split normals, transformed with the geometry. Gated by the new
  **Import Normals** option (on by default).

## [1.8.17] - 2027-01-01

### Added

- **Grouped texture-animation UV layers.** Per-frame UV layers are
  now shared by every polygon running the same animation pattern
  (`texanim_g<group>_<frame>`), so the 8-layer limit no longer
  eats frames of shapes whose many polygons repeat one pattern.
- **Per-frame UV layers for animated textures.** Meshes with
  `TEXTANIM` gain extra UV layers (`texanim_<poly>_<seq>_<frame>`),
  each holding one animation frame's UV coordinates for the
  animated polygons, mapped through the game's merge data.
- **Texture-animation control data.** Meshes now carry their
  `TEXTANIM` entries (sequences, speeds, frame texture indices and
  per-frame UV coordinates) and `SHPMRGDT` merge data as
  `avp_textanim_*` / `avp_mrgdt` properties.
- **Poly-change info on fragment subshapes.** Inline-fragment meshes
  now carry their `SHPPCINF` records (`avp_poly_original_verts` /
  `avp_poly_changes`), like top-level shapes and morph targets.
- **Preset palette entries and TLT config blocks.** `SETPALST`
  entries (name/size/flags/startpos) and `TLTCONFG` intensity
  blocks are now recorded as environment properties on the main
  level collection (palette pixels themselves are not copied).

## [1.8.12] - 2026-12-31

### Added

- **File version and game-mode graphics references.** `RIFVERIN`
  is recorded as `avp_rif_version`, and `RIFCHILD` external-graphics
  references (88 in retail) as indexed `avp_rifchild_*` properties,
  both on the main level collection.
- **Length and loop of a character sequence.** Every action carries the
  length its sequence has in the file, in milliseconds
  (`avp_sequence_time`, 0 means that the game decides), and whether the
  game plays it round and round (`avp_sequence_loops`) or holds its last
  pose. A single pose with a length lasts that long.

### Fixed

- **Textures were upside down.** The pictures unpacked from the game's
  archives were written with their rows in reverse, so every surface
  showed its picture upside down. Where one picture holds several things,
  the wrong one appeared: the floor of `Hangar`'s first room showed signs
  and not its grating. Models were affected too. Pictures are now written
  the right way up. In a `_ffl_unpacked` folder written by an older
  version the upside-down pictures are written again on the next import.
  Nothing else in the folder is touched: a picture you have painted over
  stays, and a warning says how many such pictures were left.

## [1.8.11] - 2026-12-30

### Fixed

- **Objects with the same name keep their own properties.** When a name was
  taken, the properties went to the object that had it first. This happened to
  an object without a name that shares its shape with another one, and a level
  opened a second time got no properties at all.

## [1.8.10] - 2026-12-30

### Fixed

- **The player start faces the right way.** Its arrow was turned the other
  way round: a start that looks left in the game looked right in Blender.
  Arrows that are right carry the property `avp_forward_from_row`, so an
  exporter can tell them from the arrows in scenes saved earlier.

## [1.8.9] - 2026-12-30

### Fixed

- **Baked rotations take the short way round.** Two neighbouring keys could
  get opposite quaternion signs. Blender then turned the bone
  or moving object the long way between them. Character sequences and
  level tracks now give every key the sign of the one before it.

- **Character keys keep their own times.** A sequence's keys were spread
  evenly over its length. Each now stands at the time the file gives it
  (`at_frame_no`), between two frames where needed. In the alien's bite
  the jaw closed later than it hurt. A sequence of length 0, which leaves
  the length to the game, lasts one second instead of a frame per key.

- **Looping sequences run back to their start.** The game moves on from
  the last key of a loop to the first, and that part was missing: the
  animation jumped. Loops now end on their first pose, and sequences that
  hold their last pose end on it. In the shipped files 769 of 1011
  sequences loop.

## [1.8.8] - 2026-12-30

### Added

- **Polygon flags on the faces.** Meshes carry the flags of each
  `SHPPOLYS` polygon (not drawn, unlit, transparent, two-sided, light
  corona and the rest) as the face attribute `avp_poly_flags`. Both
  triangles of a 4-corner polygon have its flags. Materials do not use
  them yet.

## [1.8.7] - 2026-12-30

### Added

- **Level name property.** The level's own name (`RIFFNAME`) is exposed
  as `avp_env_level_name` on the main level collection. The game derives
  the ids of its objects from it. Files without one get no property.

## [1.8.6] - 2026-12-30

### Added

- **Track section properties.** Track empties now carry the time, start
  and end point, start and end rotation and object offset of every
  `OBJTRAK2` section (`avp_track_section_times`, `_start_points`,
  `_end_points`, `_start_quats`, `_end_quats`, `_offsets`), and the
  `avp_index` of the object they move (`avp_track_parent_index`). The
  baked animation still gives every section the same length.

## [1.8.5] - 2026-12-30

### Added

- **Module lists.** The modules a module draws (`VMDARRAY`, in drawing
  order, with the place to go on at behind a shut door) and the modules
  next to it (`ADJMDLEP`, with the point where they meet) are now
  imported as `avp_visible_*` and `avp_adjacent_*` properties. The
  numbers in them are the `avp_index` of the other modules.

## [1.8.4] - 2026-12-30

### Added

- **Light-set name property.** `LTSETHDR` names are parsed into
  `scan.lightset_names` and exposed as `avp_env_lightset_name` on
  the main level collection.

## [1.8.3] - 2026-12-30

### Added

- **SOUNDEXD alt-location empties.** ALTLOCAT locations from sound
  extra data (`SOUNDEXD`) are now imported as empties together with
  the other ALTLOCAT contexts (Import Alt. Locations).

## [1.8.2] - 2026-12-30

### Added

- **SOUNDEXD sound extras.** Sound empties matched by name to a
  `SOUNDEXD` record gain `avp_soundexd_*` presence and ALTLOCAT
  group/count properties. (ALTLOCAT empties for this context remain
  deferred.)

## [1.8.1] - 2026-12-30

### Added

- **PLACHIER hierarchy extras.** Hierarchy empties now carry their
  `PLHISEQU` animation-sequence fields and timed sounds
  (`avp_hier_seq_*`), the hierarchy's `INDSOUND` properties, and its
  `AVPSTRAT` strategy properties when present.

## [1.8.0] - 2026-12-30

### Added

- **Pre-placed decals.** `AVPDECAL` records are imported as textured
  quad meshes (`Geometry > Decals`) sampling the special-FX atlas
  (`Common\partclfx.RIM`) at the per-type UV rectangles from the
  game's decal table, with `avp_decal_*` source properties. Gated by
  the new **Import Decals** option (on by default).

## [1.7.9] - 2026-12-28

### Added

- **Level environment properties.** Environment singletons
  (`AMBIENCE`, `SOUNDDIR`, `AVPENVIR`, `GLOGENDC`, `ENVACOUS`,
  `RANTEXID`, palette/TLT headers and game-mode headers) are parsed
  and recorded as `avp_env_*` custom properties on the main level
  collection. Bulk binary tables behind the palette headers are not
  copied.

## [1.7.8] - 2026-12-28

### Added

- **Track placement binding.** The scan now binds each `OBJTRAK2`
  track to its placement (`scan.track_info`), and baked track
  empties record the parent object tag (`avp_track_parent`).
- **Track sound properties.** `TRAKSOUN` chunks are parsed and
  stored on track empties as per-role properties
  (`avp_track_sound_start_*`, `_mid_*`, `_end_*` with
  wav/inner/outer/volume/pitch/flags/index), mirroring the runtime
  (first chunk per role wins).

## [1.7.7] - 2026-12-28

### Added

- **SHBMPNAM entries.** External-shape bitmap lists (`SHBMPNAM`
  chunks from GAMEMODE) are recorded as custom properties on the
  main level collection (`avp_shbmpnam_count` plus per-entry
  rif/shape/flags/version/bitmaps keys).
- **SHPPCINF poly-change info.** Meshes built from shapes carrying
  `SHPPCINF` gain `avp_poly_original_verts` and `avp_poly_changes`
  properties. Subshape-level records are not represented (subshape
  geometry is merged into the parent shape mesh).

## [1.7.6] - 2026-12-28

### Added

- **Import Particle Generators option.** Particle emitters now have
  a dedicated toggle (off by default; the Debug preset turns it on)
  instead of following Import AVPGENER.

## [1.7.5] - 2026-12-28

### Added

- **Particle generators.** `PARGENER`/`PARGENDA` emitters are now
  imported as empties in the Generators collection with their pacing
  fields and spawn weights, plus `INDSOUND` sound properties when
  present (gated by Import AVPGENER, like other generator empties).

## [1.7.4] - 2026-12-28

### Added

- **Shape header and fragment-sound properties.** Meshes now carry
  `avp_shape_version`/`avp_shape_flags`/`avp_shape_lock_user` from
  their shape header, and fragment parents/resources carry the
  `FRGSOUND` wav/range/volume/pitch as `avp_frag_sound_*` properties.

## [1.7.3] - 2026-12-27

### Added

- **Fragment subshape names.** `SHPFNAME` names of inline fragment
  sub-shapes are imported as `avp_frag_name` properties.

## [1.7.2] - 2026-12-28

### Added

- **Door strategy properties.** `StratDoor` data (door flags, open/
  close times) is imported as `avp_door_*` properties on door objects
  in the Doors and Modules collections.

## [1.7.1] - 2026-12-28

### Added

- **Placed-object strategy properties.** Remaining `AVPSTRAT`
  strategies on placed objects (simple objects incl. pickup
  subtype/mass/integrity/target, lighting, track and track-destruct
  point effects, fan speeds, platform-lift flags) are imported as
  `avp_strat_*` properties; every placed object with a strategy also
  gets `avp_strat_type`.

## [1.7.0] - 2026-12-27

### Added

- **Alternate-location empties.** With the new **Import Alt. Locations**
  option (off by default), every `ALTLOCAT` position of placed objects
  and generators becomes an empty in a dedicated `AltLocations`
  collection, transformed like the rest of the level.

## [1.6.4] - 2026-12-27

### Added

- **Shape/module metadata properties.** Shape centres (`SHPCENTR`),
  module acoustics (`MODACOUS`), AI master/slave links
  (`AIMODMAS`/`AIMODSLA`) and alternate locations (`ALTLOCAT`) are
  now imported as `avp_*` properties on the placed objects.

## [1.6.3] - 2026-12-27

### Added

- **Placed-light properties.** `PLOBJLIT` data (brightness, spread,
  range, up/down colours, fade/up/down/start times, light and
  on/off types, flags) is imported as `avp_*` properties on the
  placed light objects' meshes.

## [1.6.2] - 2026-12-27

### Added

- **Generator extended settings.** `GENEXSET` pacing/limit and the
  per-type spawn weights (`AVPGENEX`, matched to generators by name)
  are imported as `avp_genex_*` properties on generator empties.

## [1.6.1] - 2026-12-27

### Added

- **Designer notes and module flags as properties.** Object notes
  (`OBJNOTES`) are stored as `avp_notes` on placed objects, and module
  flags (`MODFLAGS`) as `avp_mod_flags` on module meshes.

## [1.6.0] - 2026-12-27

### Added

- **Virtual objectives.** Message, mission-objective and
  self-destruct strategies of `SPECLOBJ` virtual objects are parsed
  and imported as empties in an `Objectives` collection behind the
  new **Import Objectives** option (off by default), with their
  strategy fields as `avp_*` properties.

## [1.5.0] - 2026-12-26

### Added

- **Switches and kill zones.** `AVPSTRAT` strategies for bin, link,
  multi and area switches (placed and virtual) and death volumes are
  parsed and imported: placed switch meshes route to a nested
  `Switches` collection under `Geometry` with `avp_switch_*`
  properties, virtual switches become empties (area switches as
  trigger-volume boxes), and death volumes become boxes in a
  top-level `KillZones` collection. Both are gated by new options
  **Import Switches** / **Import Kill Zones** (off by default; the
  Debug preset turns them on).
- **Custom Properties coverage.** Rotations from AVPSTART/CAMORIGN
  matrices are now applied; generator subtype/texid, light
  number/flags, level-track flags/timer/sections, full patrol-path
  module lists and placement identity (`avp_index`, `avp_shape_id`,
  `avp_obj_flags`) are recorded on the imported objects.

### Changed

- **Custom Property formats.** Bounding boxes, waypoint extents,
  hierarchy ids and player-start module ids are now stored as numeric
  arrays instead of `str(tuple)` text (breaking for scripts reading
  them as strings).

## [1.4.2] - 2026-12-26

### Changed

- **Import Fragments is off by default** (operator default and the
  Default preset). Inline fragment meshes are opt-in; fragment
  resources referenced by name are still imported.

## [1.4.1] - 2026-12-26

### Added

- **Geometry is split into Modules / Doors / Pickups / Shapes.**
  Placed objects now land in nested subcollections under `Geometry`:
  morphing door/hatch shapes in `Doors`, weapons/ammo/items (read from
  the object's `AVPSTRAT` pickup type) in `Pickups`, module-flagged
  architecture in `Modules`, and everything else in `Shapes`.
  Character imports are unchanged (bones stay in `Geometry`).

## [1.4.0] - 2026-12-25

### Added

- **Fragment system.** `FRAGTYPE`/`FRGTYPSC` types and `SHPFRAGS`
  (typed and inline sub-shapes) are now parsed, resolved by runtime
  name, and imported into a dedicated `Fragments` collection, with
  `avp_frag_*` properties linking parents, types and resources.
  Inline fragments are gated by the new **Import Fragments** option
  (on by default; FAST turns it off).
- **Named unplaced shapes are imported as resources.** Shapes without
  a placed object that carry a runtime name (ammo, pickups, weapons)
  land in `OrphanResources` in local space at the game's global scale.
- **`GAME_PIVOT` pivot mode** — vertices stay local and the object
  origin/rotation come from `OBJHEAD1`, the game's own pivot.

### Changed

- **Default pivot is now the game pivot.** Imported world geometry is
  unchanged; object origins now sit at the pivot stored in the RIF.
  The previous modes remain as legacy baked modes.
- **Geometry always comes from inside the imported RIF.** The
  `shape_rifs/` directory is no longer needed (or read) to import a
  level faithfully — the game itself renders the inline copy.

### Removed

- **External RIF selection** (`Auto` / `Prefer ext` / `Prefer placeholder`).
  The external copy is an editor library master that can differ in
  scale and tessellation from the level's inline shape; the runtime
  never substitutes it. Scripts setting `ext_rif_strategy` will break.
- **Orphan Shapes option** (Skip/Keep at origin/Infer). Unplaced shapes
  are now classified deterministically: fragment resources, named
  resources, or skipped when nameless (the game cannot reach them).
- **Mark Missing SHPEXTFL** debug markers — nothing external is
  resolved any more, so there is nothing to mark.

## [1.3.4] - 2026-12-25

### Removed

- **Bitmap Mode removed.** The option never changed which texture was loaded:
  material lookup already uses the polygon's 12-bit texture index
  (`colour & 0xFFF`). The dead operator property, its UI control and the
  unused parameter plumbing have been removed.

## [1.3.3] - 2026-12-06

### Fixed

- **Levels keep their own scale.** Some levels store a scale in `ENVSDSCL`
  and the game multiplies its global scale by it when it places the level
  (`Projload.cpp`, `set_local_scale`). The importer ignored the chunk, so
  those levels came in larger than in the game. Five shipped levels carry
  it: `Area52`, `Vaults` and `Vaults_M` at 0.8, `nostromo` and
  `nostromo_coop` at 0.9 — they used to import 25% and 11% too large. The
  level scale now multiplies the **Scale World** option and applies to
  geometry, markers, lights, paths and animations alike. A malformed or
  out-of-range value is ignored with a warning instead of failing the
  import.

- **Sound wave names are read again.** A `SOUNDOB2` stores its sound name
  and its wave name back to back, with no padding between them
  (`SNDCHUNK.CPP:64-71`). The importer skipped to a 4-byte boundary between
  the two, so most wave names came out wrong or empty (1,514 of 2,062 in the
  shipped levels). Both names are now read straight after each NUL, and an
  unterminated name is reported instead of read past the end.

- **Bitmap lists follow the game's header.** The entry count is the low 16
  bits of the list's first word; the high 16 bits are the chunk version,
  which the importer used to treat as part of the count. It is ignored now
  (the game keeps it on the chunk, not on the entries). An entry index
  outside 0..32767 or a name without a terminator is named and skipped
  instead of shifting the rest of the list.

- **Damaged polygon records are named, not drawn.** A polygon is a 36-byte
  record: four header words, three or four corner slots and a `-1`
  terminator. The importer used to read only the first 32 bytes and accept
  any four non-negative numbers, so a shifted or damaged record silently
  became a distorted face. A record that does not hold a 3- or 4-corner
  polygon with a terminator is now logged with its index and skipped. All
  914,184 polygons of the 63 shipped levels are valid, and the texture and
  UV reading is unchanged: the game's own masks (`0xFFF` for the bitmap,
  the `0xF000` UV extension) are kept as they were.

### Changed

- **Materials are named by the game's own RIM path.** A material is called
  `Envrnmts\Battle\Cliff04.RIM` — the full logical path, extension and
  case kept, `graphics\` stripped — instead of
  `<level>_envrnmts_battle_cliff04`. The path is also stored in a new
  `RIM_PATH` property (the one BlendAvP writes), next to `avp_tex_path`.
  Names longer than Blender's 63 bytes keep their tail.
- **Re-importing a level adds no duplicate materials.** Before creating a
  material the importer now looks for one already bound to the same texture
  by `RIM_PATH` or `avp_tex_path`, so a second import, or one into a
  `.blend` that already holds BlendAvP's texture library, reuses it (and
  fills in a missing image instead of making a copy).

## [1.3.2] - 2026-10-26

### Fixed

- **UVs now match the game.** The RIF stores UVs as integer texel
  indices of the bitmap a polygon uses, and the engine draws the texel
  centres with v measured from the top of the image
  (`Kshape.c` shifts the index into 16.16, `d3d_render.cpp` divides by
  the loaded image size and adds half a texel). The importer used to
  divide every UV by a fixed 128 and kept v unflipped, so textures were
  mirrored vertically and 256px bitmaps were tiled at the wrong scale.
  UVs are now converted per polygon with
  `u = (u + 0.5) / width`, `v = 1 - (v + 0.5) / height` using the actual
  size of the resolved texture (falling back to 128 when the bitmap has
  no file); the fixed `/128` scale is gone.

## [1.3.1] - 2026-10-20

### Changed

- **"Import Morph" lives in the Data section** next to the other
  opt-in import types, and its meshes go into a dedicated
  `<level>_Morphs` collection instead of the level geometry, so they
  can be hidden or deleted in one click and never mix with the visible
  mesh. The collection is only created when the option is on. Auto
  Smooth now covers the morph collection too.

## [1.3.0] - 2026-10-20

### Added

- **Morph target import** (`Data > Import Morph`, off by default).
  A shape that morphs carries `SHPMORPH` next to its own geometry; its
  `SUBSHAPE` children are the alternate meshes the game blends to
  (doors, hatches, the xenoborg morph room). With the option on, each
  target is imported as its own mesh placed with the parent shape's
  transform, marked `avp_type = "morph"` with `avp_morph_parent` and
  `avp_morph_index`, and it reuses the parent's materials. Off by
  default because the game never draws these as objects of their own:
  importing them adds hidden duplicates to every level. Targets whose
  parent shape has no placement in the level are skipped and counted.

## [1.2.0] - 2026-10-11

### Changed

- **Converted further towards the Extensions platform requirements.**
  `bl_info` was dropped from `__init__.py` (the manifest is the single
  source of metadata, as the manual's conversion guide asks) and the
  undocumented `tracker` key was removed from the manifest, which keeps
  only documented fields. Verified against every rule on the "How to
  Create Extensions" page: manifest fields, tag list, permission
  wording, `[build]` patterns, package contents and relative imports.
- **Textures are resolved by path, and materials are named after them.**
  The bitmap's stored game path now decides which file is loaded
  (accepting the tree's `graphics/` prefix and the `.rim` extension),
  the bare file name is only used when exactly one file carries it, and
  every ambiguous or missing lookup is counted and printed in the import
  summary. 3,328 of the 3,342 bitmap references in the shipped levels
  resolve by path; the 14 that cannot are `Common/weapon01`, `Common/
  extrs09` and `Common/EdObjects5`, which no archive contains. Material
  names are derived from the texture path (`Stat101_Common_Lights`,
  `Stat101_Envrnmts_Towers03_Lights`), so the two different `lights.rim`
  textures can no longer alias onto one material, and each material
  records its source path in `avp_tex_path`. Two textures that would
  nonetheless collide get a deterministic path hash appended.
- **MATCHIMG rules are parsed and applied correctly.** The
  `ImageDescriptor` record was being read without its 4-byte alignment
  padding, so most rules decoded as garbage or were missed; all 50
  chunks and 2,128 rules now parse, and a substitution uses the rule's
  own path (the engine's behaviour) instead of its bare file name,
  preferring the rule whose RIM name matches the bitmap.

## [1.1.0] - 2026-10-11

### Added

- **Waypoint import** (`Data > Import Waypoints`, off by default). Each
  AI module's Alien navigation volumes (`WAYPOINT` chunks inside
  `MODULEDT`) are imported as cube empties sized to the volume, placed
  at the volume's aim point, with the links to neighbouring volumes
  stored as `avp_wp_link_indices` / `avp_wp_link_flags` properties.
  Objects land in a `<level>_Waypoints` subcollection that is only
  created when the option is on. The ground/marine half of the same
  chunk is not imported: it was superseded by `AVPPATH2` patrol paths
  before release and none of the 664 retail chunks carries the
  `WaypointFlag_FirstGroundWaypoint` marker.

### Fixed

- **AI patrol paths (`Data > Import AVPPATH2`) are placed correctly.**
  A path is an ordered list of AI modules, not of coordinates: the
  per-point location field is zero in all 1116 retail points, and the
  game walks from module to module using each module's world position.
  The curve is now built through the referenced modules' `OBJHEAD1`
  positions instead of through the point records (which stacked every
  point at the level origin). Points whose module has no `OBJHEAD1` in
  the file are skipped, and each path object now carries
  `avp_module_index`, `avp_point_flags` and `avp_flags`.
- Paths whose stored name is empty are imported instead of dropped (one
  such path exists in `Nost03.RIF`), a truncated point list makes the
  parser return "malformed" instead of silently shortening the path, and
  `PathFlag_LoopPath` now actually closes the curve (the cyclic flag was
  being set on the curve datablock instead of the spline).

### Changed

- **Packaging**: the Extensions ZIP is now produced by Blender itself
  (`blender --command extension build`) instead of a hand-rolled zip, so
  the package contains only what the add-on needs at run time (`docs/`,
  `tests/` and `tools/` are excluded in the manifest). Both build
  targets land in `builds/` and carry the version in their file names:
  `avp_rif_importer-<version>.zip` and
  `avp_rif_importer-<version>-legacy.zip`.
- **Versioning**: Blender owns extension versioning, so the import-time
  `_check_version_consistency` self-check was removed; `bl_info`,
  `blender_manifest.toml` and `_version.py` are still updated together
  by hand.

## [1.0.0] - 2026-09-25

Initial public release.

### Added

**Formats**
- Import of AvP (1999, Rebellion) `.RIF` files:
  - `REBCRIF1` - Huffman-compressed container
  - `REBINFF2` - raw container
- Recursive chunk parser with size and bounds validation.

**Geometry**
- Shape geometry (`OBJSHPGRP` / SHAPES subtree): vertex positions,
  polygon colours (unsigned), UV indices, bitmap list, per-shape
  material slots.
- Material creation from bitmap lists with texture assignment.
  `SHPEXTFL` local bitmaps take priority over `ext_bitmaps`.
- Object placements (`RBOBJECTS`) mapped N:N onto imported shapes.

**Character rigs**
- Character hierarchy (`OBJCHIER`) parsing via `parse_objchier_tree`.
  Hierarchy is nesting-based; wrapper chunks without `OBJHIERD` are
  transparent.
- Armature construction with per-bone head/tail derived from shape
  vertices.

**Animation**
- Character animation (`OBANALLS`) baking to Blender Actions.
  Frames are bone-local; root uses `apply_axis(trans)` plus
  axis-mapped quaternion, children use direct translation and
  quaternion.
- Level track animation (`OBJTRAK2`) with pivot travel and
  Catmull-Rom interpolation (76-byte sections, 8-byte trailer).
- NLA track creation with default unmute by
  `(sequence_number, sub_sequence_number)`.

**Extras**
- Marker import (level spawn and camera markers).
- Light import.
- FFL texture extraction (`ffl_extractor/` + `ffl_bridge.py`):
  locates `fastfile/*.ffl`, unpacks ILBM/ByteRun1 to PNG in
  `fastfile/_ffl_unpacked/`, reuses cache on repeat imports.
  `Snd*.ffl` and non-RFFL archives are skipped.

**UI**
- `File -> Import -> Aliens vs Predator RIF (.rif)` operator with
  presets and per-category toggles (geometry, materials, rig,
  animation, markers, lights, FFL extract).
- Import summary panel with counts and timings.

### Notes

- Target renderer: **Eevee**.
- Requires Blender 3.0 or newer. Blender 4.4+ layered Actions
  supported via API fallback; legacy `Action.fcurves` (3.x-5.x)
  also supported.
- Axis conversion `apply_axis(x, y, z) = (x, z, -y)` converts AvP
  Z-up to Blender Z-up throughout.
- AvP `.RIF` uses a Huffman codec. `sum(counts)` in the header
  equals alphabet size (~257), not `us` (byte size).
- `parse_chunks` validates `size >= 12` and bounds before recursing;
  invalid chunks return `None` with `log.debug` (normal recursive
  path can produce false positives).

### Testing

- 184 unit tests, all green. Coverage:
  - binary reader, chunk parser, Huffman codec
  - parsers: shapes, bitmaps, markers, lights, char_anim, level_track
  - pure helpers: geometry, utils, `char_baker` FCurve iteration
  - hardening (sanity caps, rollback, chunk bounds)
  - double-import safety (collection lookup vs
    `bpy.data.objects.get`)

### Packaging

- `blender_manifest.toml` for Blender 4.2+ Extensions platform.
- `bl_info` retained in `__init__.py` as fallback for Blender 3.x-4.1
  (removed again in 1.2.0 - the manifest is the single source of
  metadata).
- Single-file version source: `_version.py` (`__version__`, PEP 396)
  plus `bl_info["version"]` literal; a self-check in `register()` warned
  on mismatch (removed again in 1.1.0 - Blender owns extension
  versioning).

[Unreleased]: https://github.com/AdiJager/BlendRIF/compare/v1.3.2...HEAD
[1.3.2]: https://github.com/AdiJager/BlendRIF/compare/v1.3.1...v1.3.2
[1.3.1]: https://github.com/AdiJager/BlendRIF/compare/v1.3.0...v1.3.1
[1.3.0]: https://github.com/AdiJager/BlendRIF/compare/v1.2.0...v1.3.0
[1.2.0]: https://github.com/AdiJager/BlendRIF/compare/v1.1.0...v1.2.0
[1.1.0]: https://github.com/AdiJager/BlendRIF/compare/v1.0.0...v1.1.0
[1.0.0]: https://github.com/AdiJager/BlendRIF/releases/tag/v1.0.0
