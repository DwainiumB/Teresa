"""Models for the search viewer (watch.py), made from the user's own game files the first time a track or kart is shown.

    teresa-search models COURSE CHARACTER VEHICLE             the game's numbers (names.py)

They go into the models folder: tracks/<course file>/ and karts/<vehicle>-<character>/. That is Nintendo's work: never share it."""
import json
import os
from pathlib import Path
import shutil
import struct
import sys

import brres
import gamefiles
from gamefiles import FILES

MODELS = Path(gamefiles.HERE) / 'models'
READY = 'ready-1.json'                                        # written last. Another number makes them all again


def kart_name(character, vehicle):
    return brres.VEHICLE_NAMES[vehicle] + '-' + brres.CHARACTER_CODES[character]


def track_ready(course):
    return course < len(FILES) and (MODELS / 'tracks' / FILES[course] / READY).is_file()


def kart_ready(character, vehicle):
    return character < len(brres.CHARACTER_CODES) and (MODELS / 'karts' / kart_name(character, vehicle) / READY).is_file()


def archive(data):
    return brres.u8_files(brres.yaz0_decompress(data))


def finish(part, folder, facts):
    """Give the folder its real name only when everything is in it."""
    (part / READY).write_text(json.dumps(facts, separators=(',', ':')), encoding='utf-8')
    if folder.exists():                                       # an older kind, or one that was cut short
        shutil.rmtree(folder)
    part.replace(folder)


def start(folder):
    part = folder.with_name(f'{folder.name}.{os.getpid()}.part')
    part.mkdir(parents=True)
    return part


# ------------------------------------------------------------------- tracks
def object_kinds(common):
    """{object number: (name, model names)}"""
    d = common['ObjFlow.bin']
    def text(raw):
        return raw.split(b'\0')[0].decode('ascii', 'replace')
    kinds = {}
    for i in range(struct.unpack_from('>H', d)[0]):
        e = d[2 + i * 0x74:2 + (i + 1) * 0x74]
        kinds[struct.unpack_from('>H', e)[0]] = text(e[2:0x22]), [r for r in text(e[0x22:0x62]).replace(';', ',').split(',') if r and r != '-']
    return kinds


def placed(kmp):
    """(object number, place, turn in degrees, size) of what stands on the course in a one-player race"""
    count, header = struct.unpack_from('>HH', kmp, 8)
    for i in range(count):
        at = header + struct.unpack_from('>I', kmp, 0x10 + 4 * i)[0]
        if kmp[at:at + 4] == b'GOBJ':
            for j in range(struct.unpack_from('>H', kmp, at + 4)[0]):
                e = kmp[at + 8 + 0x3C * j:at + 8 + 0x3C * (j + 1)]
                if struct.unpack_from('>H', e, 58)[0] & 1:
                    v = struct.unpack_from('>9f', e, 4)
                    yield struct.unpack_from('>H', e)[0], v[:3], v[3:6], v[6:]


def make_object(data, path):
    """One still model as a .glb. False if it moves by itself or has nothing to draw."""
    r = brres.Reader(data)
    contents = brres.brres_contents(r)
    if contents.get('AnmChr(NW4R)'):
        return False
    pictures, slides, g, any_ = brres.brres_textures(r, contents), brres.parse_srt0(r, contents), brres.Gltf(), False
    for name, at in contents.get('3DModels(NW4R)', []):
        if 'shadow' not in name.lower():
            parts = brres.model_primitives(g, 'obj', brres.Mdl0(r, at, name), pictures, track=True, srt_map=slides)
            if parts:
                g.add_node(name, parts)
                any_ = True
    if any_:
        g.save(str(path))
    return any_


def make_track(course):
    folder = MODELS / 'tracks' / FILES[course]
    race = Path(gamefiles.game_root()) / 'Race'
    files = archive((race / 'Course' / (FILES[course] + '.szs')).read_bytes())
    part = start(folder)
    try:
        if not brres.convert_course(files, str(part)).get('track.glb', {}).get('triangles'):
            raise ValueError('The track has no model that can be shown')
        kinds, made, objects = object_kinds(archive((race / 'Common.szs').read_bytes())), {}, []
        for number, place, turn, size in placed(files['course.kmp']):
            name, models = kinds.get(number, ('', []))
            if 'itembox' in name.lower():                     # not in time trials
                continue
            for model in models:
                if model not in made:
                    shared = race / 'Course' / 'Object' / (model + '.brres')
                    data = files.get(model + '.brres') or (shared.read_bytes() if shared.is_file() else None)
                    try:
                        made[model] = bool(data) and make_object(data, part / f'object-{model}.glb')
                    except Exception:                         # a missing tree is no reason to show nothing
                        made[model] = False
                if made[model]:
                    objects.append(dict(file=f'object-{model}.glb', name=name, place=place, turn=turn, size=size))
                    break
        finish(part, folder, dict(objects=objects, sky=(part / 'sky.glb').is_file()))
    finally:
        shutil.rmtree(part, ignore_errors=True)


# -------------------------------------------------------------------- karts
def wheels(bsp):
    out = []
    for w in range(4):
        at = 0x1A4 + w * 0x2C
        _, _, travel, x, y, z, turn, _, _ = struct.unpack_from('>9f', bsp, at + 4)
        out.append(dict(on=struct.unpack_from('>H', bsp, at)[0], place=[x, y, z], travel=travel, turn=turn))
    return out


def make_kart(character, vehicle):
    name = kart_name(character, vehicle)
    data = gamefiles.kart_file(name)
    if not data:
        raise ValueError(f'Race/Kart/{name}.szs was not found in the game files')
    common = archive((Path(gamefiles.game_root()) / 'Race' / 'Common.szs').read_bytes())
    handle = None
    if vehicle >= 18:                                         # bikes: where the handlebar is and how it leans
        f = struct.unpack_from('>44f', common['bikePartsDispParam.bin'], 4 + 176 * (vehicle - 18))
        handle = dict(position=f[3:6], rake=f[6])
    seat = struct.unpack_from('>14f', common['kartDriverDispParam.bin'], 8 + (vehicle * 48 + character) * 56)
    mount = next(v for k, v in common.items() if k.split('/')[-1] == brres.VEHICLE_NAMES[vehicle] + '.bsp')
    folder = MODELS / 'karts' / name
    part = start(folder)
    try:
        brres.convert_kart(archive(data), str(part), seat, handle)
        finish(part, folder, dict(vehicle=brres.VEHICLE_NAMES[vehicle], handle=handle, wheels=wheels(mount)))
    finally:
        shutil.rmtree(part, ignore_errors=True)


def main():
    course, character, vehicle = (int(n) for n in sys.argv[1:4])
    if not track_ready(course):
        make_track(course)
        print('track', flush=True)
    if not kart_ready(character, vehicle):
        make_kart(character, vehicle)
        print('kart', flush=True)
    return 0
