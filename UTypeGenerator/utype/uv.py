"""Face-corner UVs in station/section coordinates, independent of block rotation."""
import json, math
from pathlib import Path
from .frame import from_block


def settings(cfg):
    raw=cfg.get('uv',{})
    if not isinstance(raw,dict): raise ValueError('uv must be an object')
    enabled=raw.get('enabled',False)
    if type(enabled) is not bool: raise ValueError('uv.enabled must be boolean')
    if not enabled: return None
    out={k:raw.get(k,d) for k,d in [('origin_sta',0.),('repeat_length_m',4.),('repeat_width_m',2.)]}
    for k,v in out.items():
        if type(v) not in (int,float) or not math.isfinite(v) or (k!='origin_sta' and v<=0): raise ValueError('Invalid uv.'+k)
    return out


def object_uv(name,a,stations,vertices,faces,labels,cfg,opts,inserted=None):
    inserted=inserted or {}; coords=[]
    mode=cfg.get('openbve',{}).get('frame_mode','block')
    origin=a.at(stations[0]); shift=cfg.get('center_offset',0.)
    for i,v in enumerate(vertices):
        base=inserted.get(i,(i,))[0]; sta=stations[base//8]; p=a.at(sta)
        if mode=='block': x,y,z=from_block(a,stations[0],v)
        else:
            r,h,f=v; c=math.cos(origin.bearing); s=math.sin(origin.bearing)
            x,y,z=origin.x+s*r+c*f,origin.y-c*r+s*f,origin.z+h
        lateral=(x-p.x)*math.sin(p.bearing)-(y-p.y)*math.cos(p.bearing)-shift
        height=z-p.z+cfg['track_offset']
        coords.append((sta,lateral,height))
    faces_uv=[]; L=opts['repeat_length_m']; W=opts['repeat_width_m']
    for face,label in zip(faces,labels):
        uv=[]
        for i in face:
            sta,x,h=coords[i]
            if label.startswith(('roof_end_','structure_end_')): u,v=x/W,h/W
            else: u,v=(sta-opts['origin_sta'])/L,(h if label.startswith('wall_') and not label.endswith('_top') else x)/W
            if not all(map(math.isfinite,(u,v))): raise ValueError('Nonfinite UV')
            uv.append([u,v])
        faces_uv.append(dict(vertices=list(face),material=label,uv=uv))
    return dict(file=name,faces=faces_uv)


def write_report(output,objects,opts):
    Path(output,'uv_report.json').write_text(json.dumps(dict(schema_version=1,face_index_base=0,settings=opts,objects=objects,face_count=sum(len(o['faces']) for o in objects)),indent=2,allow_nan=False),encoding='utf-8')
