# UTypeGenerator — independent Python prototype U-01/U-02/U-03

Uses **BVEParser `bve_alignment.txt`** as its only alignment input. Does not depend on RailwayMapStudio.

## Run

```powershell
cd UTypeGenerator
python -m unittest discover -s tests -v
python main.py samples/bve_alignment.txt configs/utype_example.json -o output
```

The sample config builds STA 1800–2100 m, including a curve and a grade, as twelve 25 m chunks. `output/manifest.json` gives placement station and CSV object filename.

## Coordinate convention

Input X/Y/Z are BVEParser global route coordinates, with `Bearing` measured in radians counterclockwise from +X (verified against input data). Output OpenBVE object axes: +X right, +Y up, +Z forward, with the object origin at its placement station's track center. Mesh Z heights are relative to that anchor. `track_offset` lowers the slab top from the track center. Wall heights are measured from slab top. The structure is gravity-vertical and does not roll with Cant.

## Important prototype limitations

- OpenBVE route integration is **not yet automatic**: the template lists station placements but does not assign FreeObj indices or edit a route file. Validate object orientation, face winding, and placement in a real OpenBVE route before approving U-03.
- Hermite interpolation preserves all 25 m anchors and their tangents. It is not an exact recreation of OpenBVE's intermediate transition-curve integration; compare against BVEParser at 5 m samples if sub-25m accuracy is essential.
- `Radius` and `Cant` are preserved but not used to solve intermediate curvature/roll in this prototype.
- `height` is preserved as metadata, not interpreted as structure height.
- Chunk end caps may be coincident at boundaries; consider disabling internal caps after visual validation.
- This prototype is suitable for a short test segment, not yet validated on a 441 km route.

## U-04-A-FIX1
8-point exterior U section, consistently outward single-sided AddFace winding,
triangulated end caps, explicit alpha 255, mesh validation (edge incidence,
orientation, duplicate and degenerate faces). Alignment core unchanged.
Sample: 12 objects, 48 vertices and 92 triangles per object.
Zero wall heights are explicitly rejected in this build; transition topology
for zero height is deferred. Object Viewer and route placement remain unverified.

## U-04-B preview
Optional config: `"openbve": {"freeobj_start_index": 10000, "object_directory": "UTYPE", "rail_index": 0, "reserved_indices": []}`.
Copy object CSV files to Railway/Object/UTYPE. Insert route_structure.txt before Track commands and merge route_track.txt by station into a COPY of the source route. Default assumes meter units. `--route path.csv` scans literal FreeObj declarations only (not Include, macros, conditional directives); use reserved_indices for all other occupied indices. Optional route_encoding sets the scan encoding. Existing route is never modified. Collision errors may leave generated meshes in output; use a fresh output directory. The reference seam check uses the original horizontal tangent frame, not the actual OpenBVE block/chord/pitch transformation. Zero rotations are provisional; actual route testing is required. No support for nonzero rail index yet.

## U-04-B-FIX1
Default export uses inverse rail-0 block chord yaw and grade pitch, based on OpenBVE CsvRwRouteParser.ApplyRouteData.cs (master, inspected 2026-12-24). Original alignment and mesh topology unchanged. Assumes 25 m original anchors, block-aligned starts, chunk lengths divisible by 25 m, and a matching route without placement compatibility hacks. A following anchor is required for each object start. `openbve.frame_mode: "legacy"` restores preview export for comparison only. Runtime validation remains required; the seam report is a mathematical model, not a RouteViewer measurement. Existing route fragments remain unchanged. Replace all generated objects together. Existing route errors and Include collision checks are not resolved by this patch.

## U-04-C-1: structure center offset

`center_offset` (metres) defaults to 0; positive shifts right of Rail 0,
negative shifts left. Applied at every sampled section before block-frame
conversion. Width, wall heights, vertical offset and FreeObj commands remain unchanged.
For the supplied route, 수서정거장.txt declares Rail 1 at +4.7 m at STA 0;
`configs/utype_double_track.json` uses +2.35 m for STA 1800–2100.
This is a constant offset, not automatic variable track-spacing extraction.

    python main.py samples/bve_alignment.txt configs/utype_double_track.json -o output_double_track

Replace all 12 objects in the existing UTYPE directory. Route Viewer verification
is pending. Existing example retains zero offset. Internal seam checks are not
an independent measurement of OpenBVE rendering.

## U-05-A BOX section (2026-12-24)

Independent section module; existing U-04-C-1 engine and CLI unchanged.

```
python -m unittest discover -s tests -v
python -m utype.box_section configs/box_example.json -o box_preview/section.json
```

Coordinates are lateral right / vertical up in metres relative to Rail 0.
Outer and inner loops are CCW; inner loop represents the void. For future
3D meshing, inner surface winding must be reversed relative to outer.
Default clear width 10 m, clear height 7 m measured from slab top, wall
0.5 m, base and roof 0.8 m, track offset 0.7 m, center offset +2.35 m.
Concrete area 24.6 m2. These are prototype dimensions, not clearance approval.
U-type wall tops must match the BOX roof underside at the interface; the
existing U-type example ends at 6 m, so it needs a 7 m interface profile
(or a different BOX height) in U-05-C. No automatic transition yet.
U-05-A outputs section JSON only; BOX mesh, CSV and runtime validation are
subsequent stages. 23 tests passed in the build environment; Windows pending.

## U-05-B BOX standalone mesh
Run `python main.py samples/bve_alignment.txt configs/box_mesh_example.json --box -o output_box`.
Copy box CSVs to Railway/Object/BOX and merge generated route fragments into a test route (replace overlapping U-TYPE placements, do not overlay them). Default indices 11000–11011. Each chunk has hollow ring end caps; shared caps remain until U-05-D. Rail 0, 25 m block frame, fixed dimensions and center offset only. Python seam validation is not runtime validation. No BOX/U transition or cant compensation yet. Use a separate clean output directory.

## U-05-C composite preview

`python main.py samples/bve_alignment.txt configs/composite_example.json --composite -o output_composite`

Expected 12 objects (6 U-TYPE + 6 BOX), 1128 triangles. Contiguous 25 m aligned segments only. Common section dimensions are shared; U endpoint heights adjacent to BOX are automatically set to BOX inner height, with changes recorded in junction_report.json. The existing section generators independently evaluate the same alignment station; six shared corner coordinates are compared in the reference world frame (not a runtime emulator). Outer U wall tops meet the BOX outer wall along its edge, not at BOX corner vertices. Internal caps remain until U-05-D. Use COMPOSITE object directory and indices 12000–12011 by default. Replace previous test route fragments rather than overlaying them. Use a fresh output directory. No runtime verification yet. Existing literal-only collision scan does not resolve includes.

## U-05-D optional internal cap optimization

Run `python main.py samples/bve_alignment.txt configs/composite_optimized.json --composite -o output_optimized`.
The new boolean `remove_internal_caps` defaults to false for compatibility. With true, internal caps are removed, exposed BOX roof ends retained, and BOX outer edges split at mixed joints to avoid T-junctions. The 300 m example has 12 objects and 980 triangles (148 fewer). Individual optimized objects are intentionally open at internal joints; the assembled surface is closed. Tests reconstruct exported CSV geometry in a common frame and weld rounded coordinates (5 decimal places) for topology checks. Actual Route Viewer rendering remains to be verified. Standalone modes are unchanged.

## U-05-E regression

Engine source unchanged from U-05-D. Run `python -m unittest discover -s tests -v`.
The new matrix covers 189 constant-radius/grade/offset combinations and four
variable-radius/grade cases, with U/BOX/U transitions. Synthetic anchors use
chord midpoint directions; this is not an OpenBVE runtime emulator. CSV vertices
are restored to world coordinates and welded at five decimal places, checked
for closed oriented topology, duplicate triangles and seam tolerance 1e-5 m.
Asymmetric walls are tested only in the standalone U generator; composite
configuration still uses symmetric heights. No new cant support.
For real-route bidirectional preview:
`python main.py samples/bve_alignment.txt configs/composite_bidirectional.json --composite -o output_bidirectional`

## U-06-A: semantic surface classification

Set `"material_report": true` in any generation config to emit `material_report.json`.
Example: `python main.py samples/bve_alignment.txt configs/composite_materials.json --composite -o output_materials`.
The report maps each zero-based AddFace ordinal to a semantic surface ID, with per-object and total counts. Classification uses section topology, including provenance of vertices inserted by cap optimization, not local normal thresholds. Closed end caps use structure_end_start/end; exposed roof-only caps use roof_end_start/end. Closed BOX end caps are not subdivided into individual materials in this stage. CSV geometry, placement and colors are unchanged. No UV, texture files or actual material rendering yet. Use a fresh output directory to avoid stale reports when disabling the option.

## U-06-B UV report
Use `python main.py samples/bve_alignment.txt configs/composite_uv.json --composite -o output_uv`.
Optional `uv.enabled` (default false), `origin_sta` (0), `repeat_length_m` (4), `repeat_width_m` (2). The report stores three UV pairs per triangle in CSV face order, including optimizer-inserted vertices. U is station distance for longitudinal surfaces; V is height above slab top for vertical walls or signed lateral distance from structure center for horizontal surfaces. End caps use lateral and height coordinates scaled by repeat_width_m. Coordinates are not clamped or wrapped. Station-based mapping does not compensate inner/outer arc-length differences. No CSV texture commands yet. Use a fresh output directory. All three generation modes supported.
