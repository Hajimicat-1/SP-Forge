# SPDX-License-Identifier: GPL-3.0-or-later
"""Keep UE 5.4 hair morph exports and mesh-owned curve metadata in the SP package."""
from struct import pack, unpack_from

from follow_mesh import (ANIM_CURVE_METADATA, EXPORT, NULL_OBJECT, SKELETAL_MESH,
                         ZenPackage, display, encode_dependencies)
from inspect_body import tags
from sp_index import check


MORPH_TARGET = 0x6DD2E79AF866B66F  # /Script/Engine.MorphTarget


def _field(props, key, types, flags=0):
    row = props.get(key)
    check(row and row[3] == types and row[4] == flags and len(row[-1]) == row[2],
          '原生形态属性不符 ' + key)
    return row[-1]


def _references(props, key, count):
    data = _field(props, key, ['ArrayProperty', 'ObjectProperty'])
    check(len(data) == 4 + 4 * count and unpack_from('<I', data)[0] == count, '原生形态数量不符 ' + key)
    return [i - 1 for i in unpack_from(f'<{count}i', data, 4)]


def _check_curves(serial, names, targets):
    props, end = tags(serial, names)
    check(serial[end:] == bytes(4), '曲线数据尾部异常')
    data = _field(props, 'CurveMetaData', ['MapProperty', 'NameProperty', 'StructProperty',
                                          'CurveMetaData', '/Script/Engine'])
    check(unpack_from('<II', data) == (0, len(targets)), '原生曲线数量不符')
    cursor = 8
    found = []
    for _ in targets:
        found.append(display(names, *unpack_from('<II', data, cursor)))
        curve, size = tags(b'\0' + data[cursor+8:], names)
        cursor += 8 + size - 1
        flags = _field(curve, 'Type', ['StructProperty', 'AnimCurveType', '/Script/Engine'])
        types, stop = tags(b'\0' + flags, names)
        check(stop == len(flags) + 1 and _field(types, 'bMorphtarget', ['BoolProperty'], 16) == b''
              and _field(types, 'bMaterial', ['BoolProperty']) == b''
              and _field(curve, 'MaxLOD', ['ByteProperty']) == b'\xff',
              '游戏原生形态曲线标记或 LOD 不符 ' + found[-1])
    check(cursor == len(data) and sorted(found) == sorted(targets), '原生形态与曲线名不匹配')


def _model(serial, names, mesh_index, lod_count, sections, gpu, limit):
    """Windows strips CPU deltas. The child still needs a nonempty model for each LOD."""
    props, end = tags(serial, names)
    check(_field(props, 'BaseSkelMesh', ['ObjectProperty']) == pack('<i', mesh_index + 1),
          '原生形态没有指向所属网格')
    check(serial[end:end+6] == bytes(4) + b'\x05\x00' and unpack_from('<I', serial, end+6)[0] == lod_count,
          '原生形态 LOD 数量或标志异常')
    start = end + 10
    stripped, vertices, base, count = unpack_from('<IIII', serial, start)
    check(stripped == 1 and 0 < vertices <= base <= limit and 0 < count <= len(sections),
          '原生形态顶点或分段无效')
    size = 20 + count*4
    model = serial[start:start+size]
    check(len(model) == size and serial[start:] == model * lod_count and model[-4:] == bytes(4),
          '原生形态 LOD 序列异常')
    indices = unpack_from(f'<{count}I', model, 16)
    check(len(set(indices)) == count and max(indices) < len(sections), '原生形态分段越界')
    check(0 < gpu['delta_count'] <= vertices, '原生形态 GPU 位移数量异常')
    allowed = [(sections[i]['first'], sections[i]['first'] + sections[i]['verts']) for i in indices]
    check(all(any(begin <= row[0] < finish for begin, finish in allowed) for row in gpu['quantized_deltas']),
          '原生形态影响了未绑定分段')
    return serial[:start-4], model, indices


def _inspect(blob, plan, decoded):
    z = ZenPackage(blob)
    names = z.names.names
    specs = plan['native_morphs']
    expected = {s['name']: s for s in specs}
    lod = decoded['first']
    stream = lod['morph_stream']
    check(z.path == plan['package'] and len(z.exports) == len(specs)+2 and
          stream and stream['morph_count'] == len(specs) == len(expected) > 0, '头发原生形态导出数量不符')
    mesh = [i for i, row in enumerate(z.exports) if row[5] == SKELETAL_MESH]
    check(len(mesh) == 1, '需要唯一的骨骼网格')
    root = mesh[0]
    def serial(index):
        offset, size = z.exports[index][:2]
        return z.payload[offset:offset+size]
    def name(index):
        return display(names, *z.exports[index][2:4])
    check(name(root) == plan['object'] and z.exports[root][4] == NULL_OBJECT, '成品头发网格名称不符')
    props, _ = tags(serial(root), names)
    targets = _references(props, 'MorphTargets', len(expected))
    curve, = _references(props, 'AssetUserData', 1)
    check({root, curve, *targets} == set(range(len(z.exports))) and
          z.exports[curve][5] == ANIM_CURVE_METADATA and
          all(z.exports[i][5] == MORPH_TARGET for i in targets), '原生形态的对象类型或引用错误')
    deps = z.dep_groups(root)
    for i in [curve, *targets]:
        check(z.exports[i][4] == root and z.dep_groups(i) == [[root+1], [], [], []]
              and i+1 in deps[2], '原生形态所属对象或依赖不符')
    check(sorted(name(i) for i in targets) == sorted(expected), 'UE 更改了原生形态名称')
    _check_curves(serial(curve), names, expected)
    models = {}
    report = []
    for index, gpu in zip(targets, stream['morphs'], strict=True):
        target = name(index)
        spec = expected[target]
        prefix, model, sections = _model(serial(index), names, root, decoded['n'], lod['sections'],
                                          gpu, lod['vertices'])
        models[index] = (prefix, model)
        # FBX can split seam vertices and add tangent-only deltas. Validate position
        # magnitudes in UE centimetres instead of assuming a 1:1 render vertex map.
        position_count = sum(any(row[1:4]) for row in gpu['quantized_deltas'])
        step = stream['position_precision']
        check(position_count and all(abs(gpu[k][j] - spec[k][j]) <= step + 0.0001
                                    for k in ('minimum', 'maximum') for j in range(3)),
              '原生形态位移丢失或缩放错误 ' + target)
        report.append(dict(name=target, lods=decoded['n'], sections=list(sections),
                           position_deltas=position_count, gpu_deltas=gpu['delta_count'],
                           batches=gpu['batch_count'], precision_cm=step, curve_on_mesh=True))
    return z, root, models, report


def rebuild_native_exports(blob, plan, decoded, mesh_bytes, lod_count, rendering_ref):
    """Keep indices and command order stable, adjusting each payload offset and dependency span."""
    z, root, models, _ = _inspect(blob, plan, decoded)
    check(not z.bulk and decoded['n'] == 1, '仅支持内联 LOD0 的 UE 头发源包')
    rows = [list(row) for row in z.exports]
    payload = bytearray()
    for i in sorted(range(len(rows)), key=lambda j: rows[j][0]):
        start, size = rows[i][:2]
        if i == root:
            data = mesh_bytes
        elif i in models:
            prefix, model = models[i]
            data = prefix + pack('<I', lod_count) + model * lod_count
        else:
            data = z.payload[start:start+size]
        rows[i][:2] = len(payload), len(data)
        payload.extend(data)
    groups = [z.dep_groups(i) for i in range(len(rows))]
    check(len(groups[root][3]) == 1 and rendering_ref == -len(z.imports)-1, '原生头发网格依赖顺序不符')
    groups[root][2].append(rendering_ref)
    dep, indices = encode_dependencies(groups)
    return b''.join(EXPORT.pack(*row) for row in rows), dep, indices, rows[root][0], bytes(payload)


def verify_native_morphs(blob, plan, decoded):
    z, root, _, report = _inspect(blob, plan, decoded)
    check(decoded['n'] == len(plan['screens']) and -len(z.imports) in z.dep_groups(root)[2],
          '原生头发成品 LOD 或渲染依赖缺失')
    return report
