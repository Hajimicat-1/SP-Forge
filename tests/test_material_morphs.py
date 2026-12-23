# SPDX-License-Identifier: GPL-3.0-or-later
"""Regression coverage for the material graph integration. No game files required."""
from pathlib import Path
import sys
import unittest
from unittest.mock import patch
from types import SimpleNamespace
import numpy as np

ROOT = Path(__file__).resolve().parents[1] / 'sp_editable_import'
with patch.object(sys, 'path', [str(ROOT), str(ROOT / 'pipeline'), *sys.path]):
    from morph_bones import encode_morph_bones
    from physics_check import _planned_bones
    from scene_report import report_text


class IntegrationTests(unittest.TestCase):
    def test_eight_weights_preserve_parent_and_displacement(self):
        source = {f'b{i}': .125 for i in range(8)}
        delta = np.array([[0., 0., .02]])
        result = encode_morph_bones(np.zeros((1,3)), [source], [('A', delta)], namespace='Hero/Test')
        row = result['weights'][0]
        self.assertEqual(len(row), 8)
        self.assertAlmostEqual(sum(row.values()), 1.)
        self.assertLess(result['stats']['max_error_mm'], 1.)
        helper, = result['added_bones']
        self.assertEqual(row[helper['bone']], source[helper['parent']])
        self.assertNotIn(helper['parent'], row)

    def test_over_budget_fails_instead_of_partial_motion(self):
        source = {f'b{i}': .125 for i in range(8)}
        delta = np.array([[0., 0., .02]])
        with self.assertRaisesRegex(ValueError, '重叠形态'):
            encode_morph_bones(np.zeros((1,3)), [source], [('A', delta), ('B', delta)])

    def test_helpers_are_unique_per_package(self):
        def bones(pkg):
            out = encode_morph_bones(np.zeros((1,3)), [{'head': 1.}],
                                     [('A', np.array([[.01,0.,0.]]))], namespace=pkg)
            return {h['bone'] for h in out['added_bones']}
        self.assertEqual(bones('body'), bones('body'))
        self.assertTrue(bones('body').isdisjoint(bones('hat')))

    def test_mixed_skeleton_order(self):
        expected, chains = _planned_bones(dict(native_bones=[['root',''],['neck','root']],
            physics_chains=[dict(parent='neck',bones=['s1','s2'])],
            morphs=[dict(bones=[dict(parent='neck',bone='SP_MB_T')])]))
        self.assertEqual(list(expected), ['root','neck','s1','s2','SP_MB_T'])
        self.assertEqual(expected['SP_MB_T'], 'neck')
        self.assertEqual(len(chains), 1)

    def test_accessory_error_in_report(self):
        row = dict(body=False,shape_keys=[dict(label='帽檐',mode='MANUAL',max_mm=.25,mean_mm=.04)])
        summary = report_text({'Hat': row},[],False,{}, {})
        self.assertIn('帽檐',summary)
        self.assertIn('0.25 mm',summary)
        self.assertIn('0.04 mm',summary)
