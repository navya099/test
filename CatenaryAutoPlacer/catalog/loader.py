import json
from pathlib import Path

def load_catalog(path):
    data = json.loads(Path(path).read_text(encoding='utf-8'))
    if data['schema_version'] != 1: raise ValueError('Unsupported schema')
    ids = [r['index'] for r in data['objects']]
    if len(ids) != len(set(ids)): raise ValueError('Duplicate index')
    return data
