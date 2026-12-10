"""Portable configuration helpers. JSON is data only, never executed."""
import hashlib
import json
import math
import os
from pathlib import Path
import re

SCHEMA = 'bencgn.arnold-ao.v1'
DEFAULTS = dict(output_dir='', size=1024, channel=2, padding=16, samples=64,
                aa=3, spread=1.0, distance=100.0, falloff=1.0,
                auto_uv=False, overwrite=True, show_framebuffer=False,
                sync_native=True)


def filename(name, *, strip_prefix=True):
    if strip_prefix and name.startswith('SM_'):
        name=name[3:]
    clean = re.sub(r'[<>:"/\\|?*\x00-\x1f]', '_', name).strip().rstrip('. ') or 'Object'
    if len(clean) > 100:
        clean = clean[:88] + '_' + hashlib.sha256(name.encode()).hexdigest()[:10]
    return 'T_' + clean + '_ORM'


def migrate_filename(name, current):
    """Update old generated names while preserving manually entered names."""
    return filename(name) if current==filename(name,strip_prefix=False) else current


def atomic_json(path, data):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    temp = path.with_name(path.name + '.tmp')
    with temp.open('w', encoding='utf-8') as stream:
        json.dump(data, stream, ensure_ascii=False, indent=2, allow_nan=False)
    os.replace(str(temp), str(path))


def validate(data):
    if not isinstance(data, dict) or data.get('schema') != SCHEMA:
        raise ValueError('This is not a BenCGN Arnold AO config')
    settings = dict(DEFAULTS)
    supplied = data.get('settings', {})
    if not isinstance(supplied, dict):
        raise ValueError('Invalid settings')
    settings.update({k:v for k,v in supplied.items() if k in settings})
    ranges = dict(size=(32,8192), channel=(1,99), padding=(0,128), samples=(1,4096),
                  aa=(1,10), spread=(0,1), distance=(0,1e9), falloff=(0,1e6))
    for key,(lo,hi) in ranges.items():
        val = settings[key]
        if isinstance(val,bool) or not isinstance(val,(int,float)) or not math.isfinite(val) or not lo <= val <= hi:
            raise ValueError('Invalid setting: ' + key)
        if key in ('size','channel','padding','samples','aa'):
            if int(val) != val:
                raise ValueError('Expected integer: ' + key)
            settings[key] = int(val)
    for key in ('auto_uv','overwrite','show_framebuffer','sync_native'):
        if not isinstance(settings[key], bool):
            raise ValueError('Expected boolean: ' + key)
    if not isinstance(settings['output_dir'],str):
        raise ValueError('Invalid output folder')
    raw = data.get('objects', [])
    if not isinstance(raw,list) or len(raw)>50000:
        raise ValueError('Invalid object list')
    rows=[]
    for item in raw:
        if not isinstance(item,dict) or not isinstance(item.get('name'),str):
            raise ValueError('Invalid object record')
        row=dict(uid=str(item.get('uid','')), name=item['name'],
                 enabled=item.get('enabled',True), size=item.get('size',settings['size']),
                 channel=item.get('channel',settings['channel']),
                 filename=item.get('filename',filename(item['name'])),
                 options=item.get('options',{}))
        if not isinstance(row['enabled'],bool):
            raise ValueError('Invalid object checkbox')
        for key,lo,hi in (('size',32,8192),('channel',1,99)):
            if type(row[key]) is not int or not lo <= row[key] <= hi:
                raise ValueError('Invalid object ' + key)
        if not isinstance(row['filename'],str) or not row['filename'] or re.search(r'[<>:"/\\|?*\x00-\x1f]',row['filename']):
            raise ValueError('Output filename must be a plain name, without directories')
        if row['filename'].endswith(('.', ' ')) or row['filename'] in ('.','..'):
            raise ValueError('Invalid output filename')
        if row['filename'].lower().endswith('.png'):
            raise ValueError('Enter the PNG filename without the .png extension')
        if not isinstance(row['options'],dict):
            raise ValueError('Invalid map options')
        for k,v in row['options'].items():
            if not isinstance(k,str) or type(v) not in (bool,int,float,str,list):
                raise ValueError('Unsupported option value')
            if isinstance(v,float) and not math.isfinite(v):
                raise ValueError('Non-finite option value')
            if isinstance(v,list) and (len(v)!=3 or any(type(c) not in (int,float) or not math.isfinite(c) for c in v)):
                raise ValueError('Invalid color option')
        row['filename']=migrate_filename(row['name'],row['filename'])
        rows.append(row)
    return dict(schema=SCHEMA,settings=settings,objects=rows,
                material_backup=str(data.get('material_backup','')))


def match_record(record, candidates):
    """Return a unique candidate; duplicate UUIDs/names never silently select one."""
    uid=record.get('uid')
    if uid:
        matches=[n for n in candidates if n['uid']==uid]
        if len(matches)==1:
            return matches[0], 'UUID'
        if len(matches)>1:
            return None, 'Ambiguous UUID; use Bind Selected'
    matches=[n for n in candidates if n['name']==record['name']]
    if len(matches)==1:
        return matches[0], 'Name'
    return None, 'Missing object' if not matches else 'Ambiguous name; use Bind Selected'
