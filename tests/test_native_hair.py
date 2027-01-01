# SPDX-License-Identifier: GPL-3.0-or-later
"""Native hair curves, compressed deltas and repeated LOD descriptors (no game assets)."""
from pathlib import Path
import struct
import sys
from types import SimpleNamespace as Row
import unittest
from unittest.mock import patch

import numpy as np

ROOT = Path(__file__).resolve().parents[1] / 'sp_editable_import'
with patch.object(sys, 'path', [str(ROOT), str(ROOT / 'pipeline'), *sys.path]):
    from hair_profile import native_target_names
    from morphs import native_hair_morphs
    from morph_stream import read_morph_stream
    from sp54layout import R
    from native_morph import _model


def test_mesh():
    leaf = 'SK_Test_C_Hair01'
    path = '/Game/Test/' + leaf
    target = dict(ObjectName=f"MorphTarget'{leaf}:Hair_Hat'", ObjectPath=path+'.1')
    return dict(Name=leaf, Package=path, Properties=dict(MorphTargets=[target]))


def gpu_bytes():
    # Two vertices. Quantized X values are -1 and +1. The second index skips a vertex.
    bits = (2 << 21) | (2 << 5) | 1
    payload = struct.pack('<III3iI3iI', 40, bits, 3, -1, 0, 0, 0, 0, 0, 0, 5 << 3) + bytes(12)
    return (struct.pack('<I',len(payload)//4) + payload + struct.pack('<I4fI4f',1,-.004,0,0,0,1,.004,0,0,0)
            + struct.pack('<5I2f',1,0,1,1,1,.004,1/2048))


class NativeHairTests(unittest.TestCase):
    def test_only_same_mesh_references(self):
        mesh = test_mesh()
        self.assertEqual(native_target_names(mesh), ['Hair_Hat'])
        refs = mesh['Properties']['MorphTargets']
        for bad in (dict(ObjectPath='/Game/Test/Other.1'), dict(ObjectName="MorphTarget'Other:Hair_Hat'")):
            with patch.dict(refs[0], bad), self.assertRaises(ValueError):
                native_target_names(mesh)
        refs.append(refs[0])
        with self.assertRaises(ValueError):
            native_target_names(mesh)

    def test_live_delta_is_in_centimetres_and_ignores_preview_value(self):
        basis = object()
        key = Row(relative_key=basis, mute=False, vertex_group='', value=.8)
        keys = Row(reference_key=basis, key_blocks={'Hair_Hat':key}, use_relative=True)
        obj = Row(data=Row(shape_keys=keys), name='Hair')
        def coords(item):
            return np.array([[.01,.02,0.],[0.,0.,0.]], dtype=np.float32) if item is key else np.zeros((2,3))
        with patch.dict(native_hair_morphs.__globals__, {'_coords':coords}):
            info, = native_hair_morphs(obj,['Hair_Hat'])
            self.assertEqual(info['delta_count'],1)
            np.testing.assert_allclose(info['minimum'], [0,-2,0])
            np.testing.assert_allclose(info['maximum'], [1,0,0])
            key.value = 0
            self.assertEqual(native_hair_morphs(obj,['Hair_Hat']), [info])
            with self.assertRaises(ValueError):
                native_hair_morphs(obj,['Missing'])

    def test_compressed_gpu_batch_and_guardrails(self):
        data = gpu_bytes()
        reader = R(data)
        value = read_morph_stream(reader,6,len(data))
        self.assertEqual(reader.p,len(data))
        self.assertEqual(value['morphs'][0]['quantized_deltas'],[(3,-1,0,0,0,0,0),(5,1,0,0,0,0,0)])
        for end, vertices in [(len(data)-1,6),(len(data),5)]:
            with self.assertRaises(ValueError):
                read_morph_stream(R(data),vertices,end)
        for offset in (0,4,12,59):
            bad = bytearray(data)
            bad[offset] = 255
            with self.assertRaises(ValueError):
                read_morph_stream(R(bad),6,len(bad))

    def test_stripped_child_needs_every_lod_and_correct_parent_and_sections(self):
        # Real tagged ObjectProperty, None terminator, UObject trailer, strip flags.
        names = ['None','BaseSkelMesh','ObjectProperty']
        obj = bytes(1)+struct.pack('<6IBi',1,0,2,0,0,4,0,3)+bytes(12)+b'\5\0'
        model = struct.pack('<6I',1,2,2,1,0,0)
        data = obj + struct.pack('<I',5) + model*5
        def run(raw, mesh=2, vertex=5):
            return _model(raw,names,mesh,5,[dict(first=0,verts=6)],
                          dict(delta_count=2,quantized_deltas=[(3,),(vertex,)]),6)
        self.assertEqual(run(data),(obj,model,(0,)))
        for bad in (data[:-len(model)], data[:-1]+b'\x01'):
            with self.assertRaises(ValueError):
                run(bad)
        with self.assertRaises(ValueError):
            run(data,mesh=1)
        with self.assertRaises(ValueError):
            run(data,vertex=6)
