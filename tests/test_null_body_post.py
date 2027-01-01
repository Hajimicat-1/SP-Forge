# SPDX-License-Identifier: GPL-3.0-or-later
"""Exercise FModel mesh selection and the empty native animation binding contract."""
import importlib
import json
from pathlib import Path
import sys
import tempfile
from types import ModuleType
import unittest
from unittest.mock import patch


ADDON = Path(__file__).resolve().parents[1] / 'sp_editable_import'
PACKAGE = '_spforge_null_post_tests'
package = ModuleType(PACKAGE)
package.__path__ = [str(ADDON)]
sys.modules[PACKAGE] = package
delivery = importlib.import_module(PACKAGE + '.delivery')
sidecar = importlib.import_module(PACKAGE + '.sidecar')
with patch.dict(sys.modules, {'bpy': ModuleType('bpy'), PACKAGE + '.bridge': ModuleType('bridge')}):
    refresh = importlib.import_module(PACKAGE + '.refresh_sidecar')


class BodyPostTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        folder = Path(tmp.name).resolve() / 'SilverPalace/Content/ArtRes/CharRes/Hero/Test/Default/Meshes'
        folder.mkdir(parents=True)
        self.model = folder / 'SK_Test_C_Body01.uemodel'
        self.model.touch()
        self.layout = delivery.resolve_source(self.model)
        self.props = dict(Skeleton='/Game/Test/Rig', PhysicsAsset='/Game/Test/Physics',
                          RenderingPhysicsAsset='/Game/Test/Rendering', ShadowPhysicsAsset='/Game/Test/Shadow',
                          PostProcessAnimBlueprint=None, LODInfo=[dict(ScreenSize=1.0), dict(ScreenSize=0.4)])
        self.record = dict(Type='SkeletalMesh', Name=self.model.stem, Package=self.layout['package'],
                           Properties=self.props, SkeletalMaterials=[dict(MaterialSlotName='Body')])

    def read(self):
        decoy = dict(Type='SkeletalMesh', Name='Other', Properties=dict(PostProcessAnimBlueprint=None))
        self.model.with_suffix('.json').write_text(json.dumps([decoy, self.record]), encoding='utf8')
        data = sidecar.read_sidecar(self.model, 0, self.layout['package'], include_record=True)
        self.assertTrue(data['source'])
        meta = dict(data, layout=self.layout, name=self.model.stem,
                    slot_source=data['slots'], slot_basis='JSON')
        del meta['mesh_record']  # An existing .blend stores only the normalized reference.
        return meta, data

    def test_explicit_null_keeps_full_body_physics_in_an_old_project(self):
        meta, data = self.read()
        self.assertFalse(refresh.pending(meta, candidate=data))
        result = delivery.profile(meta)
        self.assertEqual(result, dict(skeleton='/Game/Test/Rig', phys='/Game/Test/Physics',
                                      rendering='/Game/Test/Rendering', shadow='/Game/Test/Shadow',
                                      screens=[1.0, 0.4], post=''))
        self.assertEqual(delivery.profile(meta, candidate=data), result)

    def test_missing_or_unreadable_post_is_not_null(self):
        for value in ({}, {'ObjectPath': 'malformed'}, '', 'None', False, 0, []):
            with self.subTest(value=value):
                self.props['PostProcessAnimBlueprint'] = value
                meta, data = self.read()
                self.assertTrue(refresh.pending(meta, candidate=data))
                with self.assertRaisesRegex(ValueError, 'post'):
                    delivery.profile(meta)
        del self.props['PostProcessAnimBlueprint']
        with self.assertRaisesRegex(ValueError, 'post'):
            delivery.profile(self.read()[0])

    def test_null_cannot_hide_an_invalid_alternate_reference(self):
        self.record['PostProcessAnimInstance'] = {'ObjectPath': 'bad'}
        with self.assertRaisesRegex(ValueError, 'post'):
            delivery.profile(self.read()[0])

    def test_native_binding_and_sidecar_change_guard(self):
        original, _ = self.read()
        self.props['PostProcessAnimBlueprint'] = {'ObjectPath': '/Game/Test/PABP.PABP_C'}
        meta, _ = self.read()
        self.assertEqual(delivery.profile(meta)['post'], '/Game/Test/PABP')
        with self.assertRaisesRegex(ValueError, '已变化'):
            delivery.profile(original)

    def test_null_cannot_waive_physics_or_lod_validation(self):
        for field in ('PhysicsAsset','ShadowPhysicsAsset','RenderingPhysicsAsset','Skeleton','LODInfo'):
            with self.subTest(field=field), patch.dict(self.props, {field: None}):
                with self.assertRaises(ValueError):
                    delivery.profile(self.read()[0])

    def test_background_check_requires_matching_record_and_refs(self):
        meta, data = self.read()
        refs = delivery.profile(meta)
        def check(source, expected):
            delivery.check_null_body_post(source, meta['name'], meta['package'], expected)
        check(data, refs)
        for field in ('skeleton', 'phys', 'shadow', 'rendering', 'screens'):
            with self.subTest(field=field), self.assertRaises(ValueError):
                check(data, {**refs, field: '/Game/Other'})
        with self.assertRaises(ValueError):
            check({}, refs)
        with self.assertRaises(ValueError):
            check(dict(data, package='/Game/Other'), refs)
        self.props['PostProcessAnimBlueprint'] = '/Game/Test/Native'
        with self.assertRaises(ValueError):
            check(self.read()[1], refs)


if __name__ == '__main__':
    unittest.main()
