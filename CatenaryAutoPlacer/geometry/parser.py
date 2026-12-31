"""Strict CSV mesh reader for the commands observed in the C03-3 assets."""
import csv
import math
from .transforms import transform, primitive

NON_GEOMETRY = {'setcolor', 'loadtexture', 'settexturecoordinates'}

def parse_meshes(data):
    for encoding in ('utf-8-sig', 'cp949') if not data.startswith((b'\xff\xfe', b'\xfe\xff')) else ('utf-16',):
        try:
            text = data.decode(encoding)
            break
        except UnicodeError:
            continue
    else:
        raise ValueError('Unsupported encoding')
    meshes = []
    for number, line in enumerate(text.splitlines(), 1):
        line = line.split(';', 1)[0].strip()
        if not line:
            continue
        fields = [v.strip() for v in next(csv.reader([line]))]
        while fields and not fields[-1]:
            fields.pop()
        if not fields:
            continue
        cmd, *args = fields
        cmd = cmd.lower()
        try:
            if cmd == 'createmeshbuilder':
                meshes.append({'vertices': [], 'faces': []})
            elif cmd in {'addvertex', 'addface', 'addface2'}:
                if not meshes:
                    raise ValueError('Missing mesh builder')
                mesh = meshes[-1]
                if cmd == 'addvertex':
                    if len(args) not in (3, 6):
                        raise ValueError('Invalid vertex arity')
                    values = tuple(map(float, args))
                    if not all(map(math.isfinite, values)):
                        raise ValueError('Nonfinite vertex')
                    mesh['vertices'].append(values[:3])
                else:
                    face = tuple(map(int, args))
                    if len(face) < 3 or any(i < 0 or i >= len(mesh['vertices']) for i in face):
                        raise ValueError('Invalid local face indices')
                    mesh['faces'].append(face)
            elif cmd.removesuffix('all') in {'translate','rotate','scale','mirror','shear'}:
                if not meshes: raise ValueError('Missing mesh builder')
                fn = transform(cmd.removesuffix('all'), args)
                for mesh in (meshes if cmd.endswith('all') else meshes[-1:]):
                    mesh['vertices'] = [fn(v) for v in mesh['vertices']]
                    if not all(math.isfinite(x) for v in mesh['vertices'] for x in v):
                        raise ValueError('Nonfinite transformed vertex')
            elif cmd in {'cube','cylinder'}:
                if not meshes: raise ValueError('Missing mesh builder')
                mesh = meshes[-1]
                vertices, faces = primitive(cmd,args)
                offset = len(mesh['vertices'])
                mesh['vertices'].extend(vertices)
                mesh['faces'].extend(tuple(i+offset for i in f) for f in faces)
            elif cmd not in NON_GEOMETRY:
                raise ValueError('Unsupported command: ' + cmd)
        except ValueError as exc:
            raise ValueError(f'Line {number}: {exc}') from exc
    return meshes

def parse(data):
    meshes = parse_meshes(data)
    vertices = [v for m in meshes for v in m['vertices']]
    if not vertices:
        raise ValueError('No vertices')
    lo = [min(v[i] for v in vertices) for i in range(3)]
    hi = [max(v[i] for v in vertices) for i in range(3)]
    return {'mesh_count': len(meshes), 'vertex_count': len(vertices), 'face_count': sum(len(m['faces']) for m in meshes), 'bounds_min_xyz': lo, 'bounds_max_xyz': hi, 'extent_xyz': [b-a for a,b in zip(lo,hi)]}
