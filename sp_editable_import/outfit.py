# SPDX-License-Identifier: GPL-3.0-or-later
"""Compile an ordered visibility forest separately from the material assignments."""
from .board import GROUP, MAT, SW
from .delivery import require


def input_links(node):
    return [link for socket in node.inputs for link in socket.links]


def display(node):
    if node.bl_idname==MAT:
        return node.label or node.name
    return node.caption.strip() or node.name


class PartGraph:
    """Each switch selects one child. A group contributes all its children.
    Walk iteratively so deeply nested groups don't hit Python's recursion limit.
    """
    def __init__(self,tree,scope):
        self.scope=scope
        self.children={}
        parent={}
        # Follow visibility wires in both directions. Unrelated frames may
        # contain unfinished switches and must not block this selection.
        nodes=[n for n in tree.nodes if n.bl_idname in (MAT,SW,GROUP) and not n.get('locked')]
        adjacent={n:[] for n in nodes}
        for link in tree.links:
            a,b=link.from_node,link.to_node
            if b.bl_idname in (SW,GROUP) and a in adjacent and b in adjacent:
                adjacent[a].append(b)
                adjacent[b].append(a)
        selected={n for n in nodes if n.get('scope')==scope}
        pending=list(selected)
        while pending:
            for peer in adjacent[pending.pop()]:
                if peer not in selected:
                    selected.add(peer)
                    pending.append(peer)
        active=[n for n in nodes if n in selected]
        for node in active:
            require(node.get('scope'),'显隐节点缺少所属网格 '+display(node))
            pin=node.outputs[1] if node.bl_idname==MAT else node.outputs[0]
            require(len(pin.links)<=1,'同一部件只能有一个上层显隐分支 '+display(node))
            for link in pin.links:
                target=link.to_node
                require(target.bl_idname in (SW,GROUP) and target in selected,'显隐目标无效 '+display(node))
                require(link.is_valid and not link.is_muted and not node.mute and not target.mute,'显隐连线无效或已静音 '+display(node))
                parent[node]=target
            if node.bl_idname!=MAT:
                require(all(len(s.links)<=1 for s in node.inputs),'每个插口只能接一条线 '+display(node))
                self.children[node]=[l.from_node for l in input_links(node)]
                require(self.children[node],'空材质组或开关 '+display(node))
        # Traverse only control links, never follow the material socket.
        self.order=[]
        self.controlled=set()
        stack=[n for n in reversed(active) if n not in parent]
        while stack:
            node=stack.pop()
            owner=parent.get(node)
            self.order.append(node)
            if node.bl_idname==SW or owner in self.controlled:self.controlled.add(node)
            stack.extend(reversed(self.children.get(node,())))
        require(len(self.order)==len(active),'材质组或开关形成循环连线，不能接回自己的上游')
        for node in active:
            require(all(link.is_valid for link in node.outputs[-1].links),'显隐连线无效 '+display(node))

    def controls(self,parts,shortcut):
        # Project one ordered tree onto each mesh's own material indices.
        # Keep empty local choices so every participant uses the same state.
        sections=dict(parts)
        owners={}
        nested=set()
        result={}
        for node in reversed(self.order):
            if node not in self.controlled:continue
            if node.bl_idname==MAT:
                owners[node]={node['scope']:node.get('mesh','')}
                if node['scope']==self.scope:
                    require(sections.get(node),'输入分支没有可导出三角面 '+display(node))
                continue
            entries=[]
            union=set()
            owners[node]={}
            for child in self.children[node]:
                slots=sections.get(child,())
                require(owners.get(child),'输入分支没有可导出三角面 '+display(child))
                owners[node].update(owners[child])
                require(union.isdisjoint(slots),'分支重复控制同一网格分段 '+display(node))
                union.update(slots)
                entries.append(dict(label=display(child),slots=sorted(slots)))
                if child.bl_idname==SW or child in nested:nested.add(node)
            sections[node]=sorted(union)
            if node.bl_idname==GROUP or not union:continue
            label=node.caption.strip() or (entries[0]['label'] if len(entries)==1 else '部件切换')
            row=dict(key=shortcut(node),label=label,node=node.name,slots=sections[node])
            if len(owners[node])>1:
                row.update(visibility_id=node['scope']+'/'+node.name,
                           visibility_meshes=sorted(owners[node].values()))
            # Preserve the old binary state and its save key for a single leaf.
            # A parent must expose an indexed choice even with one child.
            if len(entries)>1 or node in nested:
                entries.append(dict(label='全关',slots=[]))
                row.update(kind='outfit',choices=entries)
            result[node]=row
        # A parent must always precede its descendants even when both cover exactly the same slots.
        return [result[node] for node in self.order if node in result]
