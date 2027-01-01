# SPDX-License-Identifier: GPL-3.0-or-later
"""Check a character board whose visibility wires cross mesh frames."""
from pathlib import Path
from types import ModuleType, SimpleNamespace
from unittest.mock import patch
import importlib
import sys
import unittest

package = ModuleType('_sp_link_tests')
package.__path__ = [str(Path(__file__).resolve().parents[1]/'sp_editable_import')]
sys.modules[package.__name__] = package
with patch.dict(sys.modules, {'bpy': ModuleType('bpy')}):
    board = importlib.import_module(package.__name__+'.board')
    outfit = importlib.import_module(package.__name__+'.outfit')
    delivery = importlib.import_module(package.__name__+'.delivery')


class Node(dict):
    __hash__ = object.__hash__
    __eq__ = object.__eq__
    __ne__ = object.__ne__

    def __init__(self, tree, kind, label, mesh):
        super().__init__(scope=mesh,mesh=mesh,sp_dual_routes=1)
        self.id_data=tree
        self.name=self.label=self.caption=label
        self.bl_idname=kind
        self.mute=False
        self.outputs=[SimpleNamespace(links=[],name='显隐控制')]
        if kind==board.MAT:
            self.outputs.insert(0,SimpleNamespace(links=[],name='材质分配'))
        self.inputs=[]
        tree.nodes.append(self)

    def connect(self, dst):
        pin=SimpleNamespace(links=[],name='显隐输入')
        link=SimpleNamespace(from_node=self,to_node=dst,from_socket=self.outputs[-1],to_socket=pin,
                             is_muted=False,is_valid=True)
        self.outputs[-1].links.append(link)
        dst.inputs.append(pin)
        pin.links.append(link)
        self.id_data.links.append(link)


class LinkedTests(unittest.TestCase):
    def setUp(self):
        self.tree=tree=Node.__new__(Node)
        tree.update(board_v1=True)
        tree.nodes=[];tree.links=[]
        self.top=Node(tree,board.SW,'衣装','Body')
        self.og=Node(tree,board.GROUP,'OG','Body')
        self.base=Node(tree,board.MAT,'body','Body')
        self.alt=Node(tree,board.MAT,'clothes','Body')
        self.cat=Node(tree,board.MAT,'Day Hat','Hat')
        self.og.connect(self.top)
        self.alt.connect(self.top)
        self.base.connect(self.og)

    def plans(self):
        self.assertEqual(board.validate_links(self.tree),[])
        def make(scope, slots):
            graph=outfit.PartGraph(self.tree,scope)
            return dict(object=scope, panel_key='F8', controls=graph.controls(
                slots,lambda n:'Alt+R' if n==self.top else 'Alt+8'))
        return [make('Body',{self.base:[5],self.alt:[6]}),make('Hat',{self.cat:[1]})]

    def test_group_uses_local_indices_and_one_button(self):
        self.cat.connect(self.og)
        body,hat=self.plans()
        groups=delivery.job_control_groups([hat,body])
        self.assertEqual(list(groups),['Alt+R'])
        self.assertEqual(len(groups['Alt+R']),2)
        self.assertEqual([c['slots'] for c in hat['controls'][0]['choices']],[[1],[],[]])
        self.assertEqual([c['slots'] for c in body['controls'][0]['choices']],[[5],[6],[]])
        self.assertEqual(len(body['controls']),1)
        self.assertEqual(self.cat['scope'],'Hat')
        self.assertEqual(self.top['scope'],'Body')

    def test_direct_switch_and_nested_hat_control(self):
        nested=Node(self.tree,board.SW,'帽子','Hat')
        self.cat.connect(nested)
        nested.connect(self.top)
        body,hat=self.plans()
        self.assertEqual([c['slots'] for c in body['controls'][0]['choices']],[[5],[6],[],[]])
        self.assertEqual([c['slots'] for c in hat['controls'][0]['choices']],[[],[],[1],[]])
        self.assertEqual(list(delivery.job_control_groups([body,hat])),['Alt+R','Alt+8'])

    def test_incomplete_batch_and_different_nodes_are_not_shared(self):
        self.cat.connect(self.og)
        body,hat=self.plans()
        for p in (body,hat):
            with self.assertRaisesRegex(ValueError,'同时选中'):
                delivery.job_control_groups([p])
        hat['controls'][0]['visibility_id']='Hat/Other'
        with self.assertRaisesRegex(ValueError,'不能共用热键'):
            delivery.job_control_groups([body,hat])

    def test_green_assignment_and_locked_material_stay_local(self):
        target=Node(self.tree,board.MI,'Body MI','Body')
        with self.assertRaisesRegex(ValueError,'材质分配'):
            board.connect(self.cat,target)
        self.cat['locked']=True
        with self.assertRaisesRegex(ValueError,'原始材质球'):
            board.validate_route(self.cat,self.cat.outputs[1],self.og)

    def test_cross_cycle_and_missing_faces_still_fail(self):
        self.cat.connect(self.og)
        with self.assertRaisesRegex(ValueError,'三角面'):
            outfit.PartGraph(self.tree,'Hat').controls({},lambda n:'Alt+R')
        other=Node(self.tree,board.GROUP,'Other','Hat')
        self.top.connect(other)
        other.connect(self.og)
        with self.assertRaisesRegex(ValueError,'循环'):
            outfit.PartGraph(self.tree,'Body')

    def test_mismatched_choices_and_empty_whole_choice_fail(self):
        self.cat.connect(self.og)
        body,hat=self.plans()
        hat['controls'][0]['choices'][1]['label']='alternative'
        with self.assertRaisesRegex(ValueError,'不匹配'):
            delivery.job_control_groups([body,hat])
        body,hat=self.plans()
        body['controls'][0]['choices'][1]['slots']=[]
        with self.assertRaisesRegex(ValueError,'没有可导出三角面'):
            delivery.job_control_groups([body,hat])
