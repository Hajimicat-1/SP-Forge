# SPDX-License-Identifier: GPL-3.0-or-later
"""Hidden hat export must not change body, hair or ordinary section checks."""
from pathlib import Path
import sys
import unittest
from unittest.mock import patch

PIPE=Path(__file__).resolve().parents[1]/'sp_editable_import/pipeline'
with patch.object(sys,'path',[str(PIPE),*sys.path]):
    from hair_profile import hidden_hat,is_hat_name
    from hair_sampling import build_sampling_regions


def plan():
    original = dict(slot='Hat01_A',material='/Game/MI_Hat')
    return dict(object='SK_Test_C_Hat01',hidden_accessory=True,original_slots=1,
                accessory_profile=dict(material_slots=[original]),
                slots=[dict(**original,placeholder=True,tris=1,source_index=None)])


class HatTests(unittest.TestCase):
    def test_explicit_hidden_hat_only(self):
        self.assertTrue(hidden_hat(plan()))
        self.assertTrue(is_hat_name('SK_Example_C_State01_Hat02'))
        self.assertFalse(hidden_hat(dict(plan(),hidden_accessory=False)))
        for name in ('SK_Example_C_Hair01','SK_Example_C_Body01','SK_Example_C_Hat01_Body','TopHat01'):
            with self.subTest(name=name),self.assertRaises(ValueError):
                hidden_hat(dict(plan(),object=name))

    def test_reject_live_geometry_and_mismatched_slots(self):
        for field in (dict(placeholder=False),dict(source_index=0),dict(tris=2),
                      dict(material='/Game/Other'),dict(slot='Hat01_B'),dict(direct=[{}])):
            current=plan()
            current['slots'][0].update(field)
            with self.subTest(field=field),self.assertRaises(ValueError):
                hidden_hat(current)

    def test_new_controls_and_physics_cannot_drive_hidden_geometry(self):
        for key in ('post','native_morphs','morphs','controls','visibility_sync','physics_chains','hair_profile'):
            with self.subTest(key=key), self.assertRaises(ValueError):
                hidden_hat({**plan(),key:['invalid']})

    def test_placeholder_does_not_emit_particles(self):
        current=plan()
        sampling=dict(bone_count=2,regions=[dict(name='0',lod=-1,filters=['Hat01_A'],
                                               source_slots=['Hat01_A'],weighted=True)])
        lod=dict(index_width=2,index_offset=0,triangles=1,sections=[dict(idx=0,triangles=1,first=0,verts=3)])
        region,=build_sampling_regions(sampling,current['slots'],current['accessory_profile']['material_slots'],
                                       lod,2,bytes(6))
        self.assertEqual((region['vertices'],region['triangles'],region['areas']),([],[],[]))
        self.assertEqual(region['bones'],[0,1])
