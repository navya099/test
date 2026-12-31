# Catenary AutoPlacer C03-3
C03-2-FIX1 extractor retained unchanged. C03-3 uses its three output files; no new dependencies for builder. Windows baseline supplied by user is bundled under baseline/.

```powershell
python catalog_builder.py baseline -o results
python -m unittest discover -s tests -v
python catalog_builder.py "C:\Temp\C03-2-FIX1" -o "C:\Temp\C03-3"
```
For fresh XLSX extraction only: `python -m pip install -r requirements.txt` then use catalog_extractor.py as before.

Outputs: catalog.json, poles.json, beams.json, brackets.json, excluded.csv, validation.json. Only PATH_MATCH accepted; original definition and classification preserved. Beam length is nominal, not measured. No geometry or placement approval. ZIP matching is inherited from the audit, not repeated here. Excluded rows cover audit candidates only, not all XLSX rows. Invalid or inconsistent inputs fail before writing results.

Python API:
```python
from catalog import load_catalog, select
c = load_catalog('results/catalog.json')
beams = select(c, component='beam', railway='일반철도', structure='토공')
```
Filters are exact after whitespace/case normalization; no automatic cross-railway fallback.

## C03-4-1 geometry parser

```powershell
python geometry_analyzer.py results/catalog.json --objects-zip "D:/bve/루트/railway/object/철도표준라이브러리/전철전력0328.zip" -o "C:/Temp/C03-4-1"
python -m unittest discover -s tests -v
```

Python standard library only for geometry analysis. Exact case-insensitive archive path match; no filename fallback. Reports JSON/CSV bounding boxes in object-local XYZ, mesh/vertex/face counts and SHA-256. Unsupported commands fail closed and mark REVIEW. Transform and primitive support is deferred to C03-4-2. No installation anchors inferred; catalog remains unchanged. Texture/material rendering is not validated. Included report is from the uploaded archive, not the local Windows archive.

## C03-4-2
Adds position-only Translate/Rotate/Scale/Mirror/Shear and All variants, Cube and Cylinder. Explicit numeric arguments required. Cube uses half extents; cylinder uses centered height and signed end radii. Synthetic tests check these conventions; exact OpenBVE primitive tessellation, winding, normals and rendering are not verified. Not a full object renderer. Installation anchors remain unverified.
Run the same geometry_analyzer.py command as C03-4-1 and `python -m unittest discover -s tests -v` (27 tests). Actual 106-object JSON report is identical to C03-4-1.

## C03-4-3 pole analysis

Run `python pole_analyzer.py results/catalog.json --objects-zip PATH_TO_ZIP -o pole_results`.
Run `python -m unittest discover -s tests -v` (33 tests).
Y is vertical; dimensions are full vertex envelopes, including attachments and foundations. Nine horizontal planes at 0, 5, 10, 25, 50, 75, 90, 95, 100 percent of height intersect face edges. Section envelope centers are candidates, not fitted structural axes or approved anchors. Origin is local (0,0,0). Installation and beam connection anchors remain null. No placement is generated. Existing parser exposes meshes via parse_meshes; parse output is unchanged. All 106 geometry report records matched the prior JSON byte-for-byte in the container. Windows and visual checks pending.

## C03-4-4 beam measurement
Run `python beam_analyzer.py results/catalog.json --objects-zip PATH_TO_ZIP -o beam_results`.
Run `python -m unittest discover -s tests -v` (39 tests).
The X-normal face-edge sections are sampled at 0, 5, 10, 25, 50, 75, 90, 95, 100 percent of the X envelope. End envelope centers are descriptive candidates only, not support anchors. Nominal length, full X width, and verified support span are distinct; the latter and both connection anchors remain null. Whole-object bounds can include legs or attachments; no semantic segmentation or OpenBVE visual verification is claimed. Negative/positive X are local object coordinates, not route left/right. Existing modules are unchanged.

## C03-4-5 — Bracket measurement
Run `python bracket_analyzer.py results/catalog.json --objects-zip PATH_TO_ZIP -o bracket_results`.
72 objects expected. X/Y sections: nine relative levels per axis. Reach is measured from local origin, not a mounting point. Envelope bias is not installation direction. All functional anchors and rotation remain null pending review. Run `python -m unittest discover -s tests -v` (46 tests). Prior geometry, pole and beam outputs were regenerated and compared byte-for-byte; see bracket_regression_report.json.

## C03-4-6
Run `python geometry_catalog_builder.py --objects-zip PATH --root . -o integrated_results`.
The builder checks index coverage, identity, archive object SHA256, bounds and section candidate consistency. All objects remain blocked for placement. Review rules: pole filename height difference >0.1m, beam height >3m (heuristic, not assembly proof), known 1145 asymmetry. Source report hashes are recorded, not independently authenticated; section geometry is not recalculated by integration. Query with catalog.geometry_loader.GeometryCatalog. Regression compares unchanged baseline files byte-for-byte, excluding README. Use a fresh output directory.

## C03-4-6-FIX1
Integration JSON files now use explicit UTF-8 bytes and LF, retaining the existing serialization options. CSV output already uses explicit newline handling and is unchanged. All six integration outputs match the original Linux baseline byte-for-byte. Windows hash verification remains pending. Run the same CLI and unittest commands as C03-4-6.

## C03-4-7
Run `python pipeline_runner.py --extraction-dir baseline --objects-zip <zip> --repeat 2 -o <new-directory>` or replace `--extraction-dir baseline` with `--index-xlsx <xlsx>` for full extraction. Output must not exist. Legacy JSON outputs are normalized to LF before downstream hashing; frozen modules are unchanged. Strict comparison requires exact bytes. Cloud snapshot run passed 60 baseline and 33 repeat comparisons. Available XLSX copies did not reproduce the approved 106 matches (43 and 0 respectively); full XLSX validation requires the Windows original. Peak memory is not measured (null). Execution logs and timing are diagnostic, not deterministic artifacts.

## C03-5-1 review preparation
Run `python review_catalog.py integrated_results/geometry_catalog.json --objects-zip PATH -o NEW_DIRECTORY`. Open index.html for the object list and three local-axis wireframe SVG projections. Red dot is local origin, not an anchor. Review ledger is pending-only; editing, approval and anchor validation are future stages. Changed ZIP hashes stop generation; a failed run may leave partial files, use a new output directory. No texture, hidden-line removal or OpenBVE rendering. Existing pipeline is unchanged.

## C03-5-2
`python pole_anchor_analyzer.py integrated_results/geometry_catalog.json --objects-zip PATH -o NEW_DIR`
Dense horizontal sections at <= 0.05 m by default; mid-height envelope median center and widths are provisional shaft candidates. Lower contiguous widened region uses 1.5x median width plus 0.01 m threshold; transition interval is sampling evidence, not a foundation or ground determination. No approval or placement is granted. Source ZIP identity and bounds checked. Output includes JSON, CSV and dense section evidence. Existing output directory rejected. No extra dependencies.

### C03-5-3 beam anchor evidence
Run `python beam_anchor_analyzer.py integrated_results/geometry_catalog.json --objects-zip ARCHIVE -o NEW_DIRECTORY`. Default X spacing <= 0.05 m. End zones are contiguous sections from each outer end exceeding middle (35–65%) median Y or Z extent by 20% + 0.01 m, limited to 35% of total length per end. Their median section centers are geometric evidence only, not support points. Height >3 m blocks end-zone inference (possible assembly, not semantic classification). All actual connections and support spans remain null; no approval. JSON LF, CSV UTF-8 BOM. Existing modules unchanged. Windows validation pending.
