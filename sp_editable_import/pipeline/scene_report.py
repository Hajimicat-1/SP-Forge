# SPDX-License-Identifier: GPL-3.0-or-later
"""Describe the assets actually selected for this build, including partial coverage."""


def report_text(checks, warnings, live, preserved, disguises):
    lines=['SP Forge · 场景兼容清单', '仅在输出模组中添加下列资源，游戏安装目录保持不变。']
    if not any(p['body'] for p in checks.values()):
        lines.append('本批没有身体网格，未改动身体专用的编队、展示或剧情资源。')
    elif live:
        lines.append('已连接本机原生资源。本地指定的资产优先。')
    else:
        lines.append('原生资源不可用。只检查本地提供的编队和剧情资产。')
    if warnings:
        lines.extend(['', '需要留意的项目', *('• '+v for v in warnings)])
    for package, row in checks.items():
        lines.extend(['',package])
        for key in row.get('shape_keys',()):
            lines.append(f"形态键 {key['label']} · {key['mode']} · 静置位移估算误差（最大 {key['max_mm']} mm，平均 {key['mean_mm']} mm）")
        if not row['body']:
            lines.append('独立部件，不作为身体或备用挂件覆盖。')
            continue
        for proxy in row.get('invitation', ()):
            lines.append('已补齐邀约代理的默认显隐分组 · '+proxy.rsplit('/', 1)[-1])
        for kind,label in [('team','编队显隐'),('display','角色展示'),('plot','剧情演员'),('followers','共骨架启动件')]:
            values=row[kind]
            lines.append(f'{label} · {len(values)} 个额外资源')
            lines.extend('  '+x for x in values)
    for package,data in sorted(preserved.items()):
        action='形态联动剧情演员 ' if data.get('redirected_for_morphs') else '保留原剧情演员 '
        lines.append(action+package+' · '+(data.get('follower') or '没有匹配的启动件'))
    for package in sorted(disguises):
        lines.append('跳过异角伪装 '+package)
    lines.extend(['','没有附加资源表示本次未写入该类覆盖，可能是无需修补、未匹配或来源不可用。'])
    return '\n'.join(lines)+'\n'
