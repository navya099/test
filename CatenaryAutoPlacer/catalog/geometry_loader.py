import json
from pathlib import Path

class GeometryCatalog:
    def __init__(self,path):
        data=json.loads(Path(path).read_text(encoding='utf-8'))
        if data['schema_version']!=1: raise ValueError('Unsupported schema')
        self._rows={}
        for row in data['objects']:
            i=row['index']
            if type(i) is not int or i in self._rows: raise ValueError('Invalid or duplicate index')
            if row['placement_ready'] is not False: raise ValueError('Approval unsupported in this version')
            self._rows[i]=row
    def get(self,index): return self._rows[index]
    def select(self,component=None,railway=None,structure=None,placement_ready=False):
        return [r for r in self._rows.values() if (component is None or r['component']==component) and (railway is None or r['catalog']['railway']==railway) and (structure is None or r['catalog']['structure']==structure) and (not placement_ready or r['placement_ready'])]
