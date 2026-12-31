"""U-06-A semantic face classification; no geometry or CSV changes."""
import json
from collections import Counter
from pathlib import Path

U_EDGES=('slab_bottom','wall_right_outer','wall_right_top','wall_right_inner',
         'slab_top','wall_left_inner','wall_left_top','wall_left_outer')
BOX_OUTER=('slab_bottom','wall_right_outer','roof_top','wall_left_outer')
BOX_INNER=('slab_top','wall_right_inner','roof_underside','wall_left_inner')


def classify_faces(kind, faces, section_count, inserted=None, mixed_ends=()):
    """Classify by section topology, not normals (which change on curves/grades).

    inserted maps optimizer-created vertex IDs to the original edge endpoints.
    mixed_ends contains section indices where only the roof cap survives.
    """
    if kind not in ('utype','box') or section_count<2:
        raise ValueError('Invalid section topology')
    inserted=inserted or {}
    labels=[]
    for face in faces:
        ids=set()
        for i in face:
            ids.update(inserted.get(i,(i,)))
        if any(i<0 or i>=section_count*8 for i in ids):
            raise ValueError('Unknown material vertex')
        sections={i//8 for i in ids}; corners={i%8 for i in ids}
        if len(sections)==1:
            s=next(iter(sections))
            if s not in (0,section_count-1): raise ValueError('Unexpected internal cap')
            label=('roof_end' if s in mixed_ends else 'structure_end')+('_start' if s==0 else '_end')
        else:
            if len(sections)!=2 or max(sections)-min(sections)!=1: raise ValueError('Invalid loft face')
            edges=[]
            if kind=='utype': edges=[({i,(i+1)%8},n) for i,n in enumerate(U_EDGES)]
            else:
                for offset,names in ((0,BOX_OUTER),(4,BOX_INNER)):
                    edges.extend(({offset+i,offset+(i+1)%4},n) for i,n in enumerate(names))
            matches=[n for edge,n in edges if corners==edge]
            if len(matches)!=1: raise ValueError(f'Unknown surface: {corners}')
            label=matches[0]
        labels.append(label)
    return labels


def report_enabled(cfg):
    enabled=cfg.get('material_report',False)
    if type(enabled) is not bool: raise ValueError('material_report must be boolean')
    return enabled


def object_report(name, labels):
    return dict(file=name, face_materials=labels, counts=dict(sorted(Counter(labels).items())))


def write_report(output, objects):
    total=Counter()
    for obj in objects: total.update(obj['counts'])
    Path(output,'material_report.json').write_text(json.dumps(dict(schema_version=1,face_index_base=0,objects=objects,counts=dict(sorted(total.items()))),indent=2),encoding='utf-8')
