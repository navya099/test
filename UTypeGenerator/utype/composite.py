"""U-05-C: contiguous U/BOX segments; retain individual closed caps until U-05-D."""
import json, math
from pathlib import Path
from .core import Alignment
from .generator import make_chunk as u_chunk, write_csv
from .box_generator import make_chunk as b_chunk
from .box_section import positive, make_box_section
from .frame import from_block
from .placement import settings, write_fragments


def generate_composite(alignment_path, config_path, out_dir, route=None):
    a=Alignment.load(alignment_path)
    cfg=json.loads(Path(config_path).read_text(encoding='utf-8'))
    step=positive(cfg,'sample_interval'); chunk=positive(cfg,'chunk_length')
    if step<.01 or chunk%25 or cfg.get('openbve',{}).get('frame_mode','block')!='block':
        raise ValueError('Requires block frame, 25 m aligned chunks and sample interval >= .01 m')
    optimize=cfg.get("remove_internal_caps",False)
    if type(optimize) is not bool: raise ValueError("remove_internal_caps must be boolean")
    segments=cfg['segments']
    if not isinstance(segments,list) or not segments: raise ValueError('Empty segments')
    plans=[]; adjustments=[]
    for i,seg in enumerate(segments):
        kind=seg['type']; start=seg['start_sta']; end=seg['end_sta']
        if kind not in ('utype','box') or not all(type(x) in (int,float) and math.isfinite(x) for x in (start,end)) or not a.stas[0]<=start<end<=a.stas[-1] or start%25 or end%25:
            raise ValueError('Invalid segment type or station range; require 25 m boundaries')
        if i and start!=segments[i-1]['end_sta']: raise ValueError('Segment gap or overlap')
        local={**cfg, 'start_sta':start,'end_sta':end}
        if kind=='box':
            local.update(inner_height=positive(seg,'inner_height'),roof_thickness=positive(seg,'roof_thickness'))
            make_box_section(local)
        else:
            # Validate common dimensions with the same BOX section contract.
            make_box_section({**local,'inner_height':1,'roof_thickness':1})
            heights=[positive(seg,'start_height'),positive(seg,'end_height')]
            for side,j in ((0,i-1),(1,i+1)):
                if 0<=j<len(segments) and segments[j]['type']=='box':
                    h=positive(segments[j],'inner_height')
                    if heights[side]!=h: adjustments.append(dict(sta=(start,end)[side],requested=heights[side],applied=h))
                    heights[side]=h
            local['wall_profile']=[dict(sta=s,left=h,right=h) for s,h in zip((start,end),heights)]
        plans.append((kind,start,end,local))
    opts=settings({**cfg,'openbve':{'object_directory':'COMPOSITE','freeobj_start_index':12000,**cfg.get('openbve',{})}},route)
    count=sum(math.ceil((e-s)/chunk) for _,s,e,_ in plans)
    if opts[0]+count-1>2147483647 or any(opts[0]<=i<opts[0]+count for i in opts[2]): raise ValueError('FreeObj index collision or overflow')
    from .materials import report_enabled, classify_faces, object_report, write_report
    material_enabled=report_enabled(cfg); material_objects=[]
    from . import uv
    uv_opts=uv.settings(cfg); uv_objects=[]
    output=Path(out_dir); output.mkdir(parents=True,exist_ok=True)
    rows=[]; previous=None; max_error=0.; joins=[]
    removed=0
    for pi,(kind,s,end,local) in enumerate(plans):
        while s<end:
            e=min(s+chunk,end); v,f=(u_chunk if kind=='utype' else b_chunk)(a,a.stations(s,e,step),local)
            if previous:
                pk,ps,pv=previous
                left=[from_block(a,ps,x) for x in pv[-8:]]; right=[from_block(a,s,x) for x in v[:8]]
                if pk==kind: error=max(math.dist(x,y) for x,y in zip(left,right))
                else:
                    # Shared bottom corners and inner floor/wall-top corners.
                    pairs=[(0,0),(1,1),(4,5),(5,4),(3,6),(6,7)]
                    if pk=='box': pairs=[(y,x) for x,y in pairs]
                    error=max(math.dist(left[x],right[y]) for x,y in pairs)
                    joins.append(dict(sta=s,from_type=pk,to_type=kind,shared_vertices=6,max_error_m=error))
                max_error=max(max_error,error)
                if error>1e-6: raise ValueError(f'Seam mismatch at {s}: {error}')
            previous=(kind,s,v); name=f'{kind}_{len(rows):04d}.csv'
            section_count=len(v)//8; inserted={}; mixed=[]
            if optimize:
                from .cap_optimizer import optimize_caps
                before=len(f)
                start_neighbor=rows[-1]["type"] if rows else None
                end_neighbor=kind if e<end else (plans[pi+1][0] if pi+1<len(plans) else None)
                v,f=optimize_caps(kind,v,f,start_neighbor,end_neighbor,local, inserted=inserted)
                if kind=="box":
                    mixed=[i for i,n in ((0,start_neighbor),(section_count-1,end_neighbor)) if n=="utype"]
                removed+=before-len(f)
            if material_enabled or uv_opts:
                labels=classify_faces(kind,f,section_count,inserted,mixed)
                if material_enabled: material_objects.append(object_report(name,labels))
                if uv_opts: uv_objects.append(uv.object_uv(name,a,a.stations(s,e,step),v,f,labels,local,uv_opts,inserted))
            write_csv(output/name,v,f)
            rows.append(dict(index=len(rows),type=kind,file=name,start_sta=s,end_sta=e,vertices=len(v),triangles=len(f)))
            s=e
    (output/'manifest.json').write_text(json.dumps(rows,indent=2),encoding='utf-8')
    write_fragments(output,rows,opts,max_error)
    (output/'junction_report.json').write_text(json.dumps(dict(joins=joins,height_adjustments=adjustments,internal_caps_retained=not optimize,triangles_removed=removed),indent=2),encoding='utf-8')
    if material_enabled: write_report(output,material_objects)
    if uv_opts: uv.write_report(output,uv_objects,uv_opts)
    return rows
