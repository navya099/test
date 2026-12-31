from decimal import Decimal
import re

def index_of(value):
    n = Decimal(str(value))
    if not n.is_finite() or n < 0 or n != n.to_integral_value():
        raise ValueError(f'Invalid FreeObj index: {value}')
    return int(n)

def compact(value):
    return ''.join(value.split())

def make_record(row):
    c = row['component']; idx = index_of(row['index'])
    if c not in ('pole','beam','bracket'):
        raise ValueError('Unknown component')
    if row['status'] != 'PATH_MATCH' or any('조립체' in row[k] for k in ('category2','category3','category4','comment')):
        raise ValueError(f'Unapproved component: {idx}')
    cat = compact(row['category2'])
    if not ((c == 'pole' and cat == '전주') or (c == 'beam' and cat == '빔') or (c == 'bracket' and '브래킷' in cat)):
        raise ValueError(f'Category mismatch: {idx}')
    if not all(row[k].strip() for k in ('path','filename','definition','candidates')) or ' | ' in row['candidates']:
        raise ValueError(f'Invalid path: {idx}')
    m = re.fullmatch(r'\s*\.freeobj\((\d+)\)\s+(.+?)\s*',row['definition'],re.I)
    if not m or int(m[1]) != idx:
        raise ValueError(f'Definition mismatch: {idx}')
    target = (row['path'].rstrip('/\\')+'/'+row['filename']).replace('\\','/').casefold()
    if not target.endswith('.csv'): target += '.csv'
    if m[2].replace('\\','/').casefold() != target:
        raise ValueError(f'Definition path mismatch: {idx}')
    length = None
    if c == 'beam':
        n = Decimal(row['category4'])
        if not n.is_finite() or n <= 0: raise ValueError(f'Invalid nominal length: {idx}')
        length = float(n)
    return {**row,'index':idx,'category2_normalized':cat,'nominal_length_m':length,'geometry_verified':False,'installation_anchors':None}
