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
