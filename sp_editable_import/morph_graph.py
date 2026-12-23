# SPDX-License-Identifier: GPL-3.0-or-later
"""Shape keys are consumers of material or switch nodes, never visibility parents."""
import bpy
import json
from bpy.props import StringProperty
from . import graph, board
from .delivery import require
from .morphs import sync_object_morphs, _slot_visibility_tests


def owner(tree, scope):
    return next((o for o in bpy.context.scene.objects if o.type=='MESH' and
                 o.get('sp_id')==scope and o.get('sp_tree')==tree and not board.numbered(o)),None)


def node_for(obj,key):
    tree=obj.get('sp_tree')
    if not tree:return None
    return next((n for n in tree.nodes if n.bl_idname==board.MORPH and
                 n.get('scope')==obj.get('sp_id') and n.get('morph_key')==key),None)


def row_for(obj,key):
    return next((x for x in obj.sp_morphs if x.key_name==key),None) if obj else None


class SPShapeNode(graph.SPBase,bpy.types.Node):
    bl_idname=board.MORPH
    bl_label='形态键'
    bl_icon='SHAPEKEY_DATA'

    def init(self,ctx):
        self.width=255
        self.use_custom_color=True
        self.color=(.10,.29,.36)
        for title in ('跟随显隐','生效条件'):
            pin=self.inputs.new('NodeSocketFloat',title)
            pin.hide_value=True
            pin.link_limit=1

    def draw_label(self):
        return '形态键 · '+self.get('morph_key','未指定')

    def draw_buttons(self,ctx,ui):
        mesh=owner(self.id_data,self.get('scope'))
        item=row_for(mesh,self.get('morph_key'))
        if not item:
            ui.label(text='形态键已删除或改名，请重新添加',icon='ERROR')
            return
        ui.prop(item,'mode',text='')
        if item.mode=='BAKE':
            ui.label(text='只烘焙当前值，忽略连线')
            return
        ui.prop(item,'label',text='名称')
        if item.mode=='FOLLOW':
            ui.prop(item,'invert')
            if not self.inputs[0].is_linked:
                ui.label(text='请连接材质或开关',icon='LINKED')
        else:
            if self.inputs[0].is_linked:ui.label(text='请切换为随部件联动',icon='ERROR')
            if item.mode=='MANUAL':ui.prop(item,'default_value',slider=True)
            if item.mode=='ANIMATED':
                ui.prop(item,'speed',slider=True)
                ui.prop(item,'playing')
            ui.prop(item,'group')
            if item.group.strip():
                ui.prop(item,'group_mode',text='')
                if item.group_mode=='SEQUENCE':ui.prop(item,'order')
        for i,pin in enumerate(self.inputs):
            if not pin.is_linked:continue
            src=pin.links[0].from_node
            if src.bl_idname==board.SW and len(graph.input_links(src))>1:
                ui.prop(item,('follow_choice','condition_choice')[i],text=('跟随','条件')[i]+'档位（从 0 起）')
        if self.inputs[1].is_linked:ui.prop(item,'condition_invert')


def add_node(obj,key,source=None):
    tree,_,_,_=graph.sync(obj)
    sync_object_morphs(obj)
    item=row_for(obj,key)
    require(item is not None,'请先创建相对形态键并同步')
    node=node_for(obj,key)
    if node is None:
        node=tree.nodes.new(board.MORPH)
        frame=board.frame_for(tree,obj['sp_id'])
        board.mark(node,frame)
        node['morph_key']=key
        peers=[n for n in tree.nodes if n!=node and n.get('scope')==obj['sp_id'] and n.bl_idname==board.MORPH]
        if peers:
            last=min(peers,key=lambda x:x.location_absolute.y)
            node.location_absolute=(last.location_absolute.x,last.location_absolute.y-max(370,last.dimensions.y+35))
        else:node.location=(350,-120)
        if item.mode=='BAKE':item.mode='FOLLOW' if source else 'MANUAL'
    if source is not None and not node.inputs[0].is_linked:
        require(source.id_data==tree,'请在同一角色蓝图内连接')
        pin=board.output_for(source,node)
        board.validate_route(source,pin,node,node.inputs[0])
        tree.links.new(pin,node.inputs[0])
        item.mode='FOLLOW'
    obj.sp_morph_index=next(i for i,x in enumerate(obj.sp_morphs) if x.key_name==key)
    graph.activate_node(tree,node)
    return node


class SPMorphNodeOperator(bpy.types.Operator):
    bl_idname='spforge.morph_node'
    bl_label='添加或定位形态键'
    bl_description='选中一个自定义材质或开关后添加形态键，可以自动连接。也可以手动连接形态联动输出'
    bl_options={'UNDO'}
    scope:StringProperty()
    key_name:StringProperty()
    source_node:StringProperty()

    def execute(self,ctx):
        try:
            editor=graph.graph_editor(ctx)
            tree=ctx.space_data.edit_tree if editor else ctx.active_object.get('sp_tree')
            obj=owner(tree,self.scope)
            require(obj is not None,'请选择该角色的可编辑网格')
            src=tree.nodes.get(self.source_node) if self.source_node else None
            node=add_node(obj,self.key_name,src)
            if editor:
                if src and len(node.inputs[0].links)==1:
                    peers=[n for n in tree.nodes if n!=node and n.get('scope')==self.scope and n.bl_idname==board.MORPH]
                    if not peers:graph.place_after(node,[src])
                board.zoom(ctx,True)
            elif not bpy.app.background:
                board.open_window(ctx,tree)
            return {'FINISHED'}
        except (ValueError,RuntimeError) as exc:
            self.report({'ERROR'},str(exc))
            return {'CANCELLED'}


class SPShapeKeysMenu(bpy.types.Menu):
    bl_idname='SPFORGE_MT_shape_keys'
    bl_label='形态键'

    def draw(self,ctx):
        tree=ctx.space_data.edit_tree
        parts=[n for n in tree.nodes if n.select and n.bl_idname in (board.MAT,board.SW) and not n.get('locked')]
        src=parts[0] if len(parts)==1 else None
        obj=owner(tree,src.get('scope')) if src else ctx.active_object
        if not obj or obj.type!='MESH' or obj.get('sp_tree')!=tree or board.numbered(obj):
            self.layout.label(text='请选择当前分区的主网格')
            return
        keys=obj.data.shape_keys
        if not keys or not keys.use_relative or len(keys.key_blocks)<2:
            self.layout.label(text='先在该网格上创建相对形态键',icon='INFO')
            return
        from .states import TESTKEY
        preview=TESTKEY if json.loads(obj['sp_origin']).get('profile') else None
        for key in keys.key_blocks:
            if key==keys.reference_key or key.name==preview:continue
            op=self.layout.operator('spforge.morph_node',text=key.name,icon='SHAPEKEY_DATA')
            op.scope=obj['sp_id'];op.key_name=key.name
            if src and not node_for(obj,key.name):op.source_node=src.name


def resolve_links(targets,plans,specs_by_plan):
    selected={obj['sp_id']:plan for obj,plan in zip(targets,plans,strict=True)}
    for obj,specs in zip(targets,specs_by_plan,strict=True):
        tree=obj.get('sp_tree')
        if not tree:continue
        seen=set()
        for node in tree.nodes:
            if node.bl_idname!=board.MORPH or node.get('scope')!=obj['sp_id']:continue
            key=node.get('morph_key')
            require(key and key not in seen,'形态键节点重复或未指定 '+str(key))
            seen.add(key)
            require(row_for(obj,key) is not None,'形态键节点已失去绑定，请检查 '+key)
            spec=next((x for x in specs if x['source_key']==key),None)
            if spec is None:continue
            require(not node.mute,'请取消形态键节点静音或切换到静态烘焙 '+key)
            for prefix,pin in zip(('follow','condition'),node.inputs,strict=True):
                if not pin.is_linked:continue
                require(prefix!='follow' or spec['mode']=='FOLLOW','请将形态键设为随部件联动，或改接生效条件 '+key)
                link=pin.links[0]
                src=link.from_node
                require(not link.is_muted and link.is_valid and not src.mute,'形态连线无效 '+key)
                source=selected.get(src.get('scope'))
                require(source is not None,'形态键 '+key+' 的来源网格未选入本批次，请同时选中并批量打包')
                if src.bl_idname==board.MAT:
                    indices=[i for i,row in enumerate(source['slots']) if row.get('uid')==src.get('uid')]
                    require(len(indices)==1,'跟随材质必须连接显隐开关或服装组 '+key)
                    tests=_slot_visibility_tests(indices,source['controls'],key)
                else:
                    require(src.bl_idname==board.SW,'形态键需要材质或开关来源')
                    ctrl=next((c for c in source['controls'] if c.get('node')==src.name),None)
                    require(ctrl is not None,'找不到形态键来源开关 '+key)
                    choice=spec[prefix+'_choice']
                    if ctrl.get('choices'):
                        choice=max(0,choice)
                        require(choice<len(ctrl['choices']),'形态键跟随档位越界 '+key)
                    else:
                        require(choice in (-1,0),'普通开关没有该档位 '+key)
                        choice=-1
                    tests=[dict(control_key=ctrl['key'],choice=choice)]
                require(tests,'形态键未关联有效的显隐规则 '+key)
                spec['_'+prefix+'_tests']=tests


CLASSES=(SPShapeNode,SPMorphNodeOperator,SPShapeKeysMenu)
