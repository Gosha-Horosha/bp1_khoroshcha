# -*- coding: utf-8 -*-
# Релайаут всех BPMN-диаграмм ЛР3: слои слева-направо, выравнивание по дорожкам,
# событийные подпроцессы — в отдельной полосе внизу дорожки, граничные события
# распределяются по нижней грани родителя, ортогональные рёбра.
import xml.etree.ElementTree as ET
import os

BPMN = 'http://www.omg.org/spec/BPMN/20100524/MODEL'
BPMNDI = 'http://www.omg.org/spec/BPMN/20100524/DI'
DC = 'http://www.omg.org/spec/DD/20100524/DC'
DI = 'http://www.omg.org/spec/DD/20100524/DI'
ET.register_namespace('bpmn', BPMN)
ET.register_namespace('bpmndi', BPMNDI)
ET.register_namespace('dc', DC)
ET.register_namespace('di', DI)
def q(ns, tag): return '{%s}%s' % (ns, tag)

SIZES = {
    'startEvent': (36, 36), 'endEvent': (36, 36),
    'intermediateCatchEvent': (36, 36), 'intermediateThrowEvent': (36, 36),
    'exclusiveGateway': (50, 50), 'parallelGateway': (50, 50),
    'task': (140, 60), 'userTask': (140, 60), 'serviceTask': (140, 60),
    'manualTask': (140, 60), 'sendTask': (140, 60), 'receiveTask': (140, 60),
    'subProcess': (180, 90), 'dataObject': (36, 50), 'boundaryEvent': (36, 36),
}
COL_W, ROW_H = 190, 110
POOL_X, POOL_HDR = 160, 30

def layout_file(path):
    tree = ET.parse(path)
    root = tree.getroot()
    collab = root.find(q(BPMN, 'collaboration'))
    procs = {p.get('id'): p for p in root.findall(q(BPMN, 'process'))}
    parts = collab.findall(q(BPMN, 'participant')) if collab is not None else []

    flows = []
    for p in root.findall(q(BPMN, 'process')):
        for f in p.iter(q(BPMN, 'sequenceFlow')):
            flows.append((f.get('id'), f.get('sourceRef'), f.get('targetRef')))
    msgflows = collab.findall(q(BPMN, 'messageFlow')) if collab is not None else []
    assoc = [(a.get('id'), a.get('sourceRef'), a.get('targetRef'))
             for p in root.findall(q(BPMN, 'process')) for a in p.iter(q(BPMN, 'association'))]

    nodes = {}
    def collect(proc, parent_sp, lane_id, proc_id=None):
        proc_id = proc_id or proc.get('id')
        for el in proc:
            tag = el.tag.split('}')[1]
            if tag == 'laneSet':
                for ln in el.findall(q(BPMN, 'lane')):
                    for ref in ln.findall(q(BPMN, 'flowNodeRef')):
                        if ref.text in nodes:
                            nodes[ref.text]['lane'] = ln.get('id')
            elif tag == 'subProcess':
                tbe = el.get('triggeredByEvent') == 'true'
                nodes[el.get('id')] = {'type': 'subProcess', 'parent': parent_sp,
                    'proc': proc.get('id'), 'lane': lane_id, 'tbe': tbe, 'collapsed': not tbe}
                collect(el, el.get('id'), lane_id, proc_id)
            elif tag == 'boundaryEvent':
                nodes[el.get('id')] = {'type': 'boundaryEvent', 'parent': parent_sp,
                    'proc': proc.get('id'), 'lane': lane_id, 'attached': el.get('attachedToRef')}
            elif tag in SIZES:
                nodes[el.get('id')] = {'type': tag, 'parent': parent_sp,
                    'proc': proc_id, 'lane': lane_id}
    for p in procs.values() if False else procs.values():
        pass
    for pr in root.findall(q(BPMN, 'process')):
        collect(pr, None, None)

    boundary_owner = {n: v['attached'] for n, v in nodes.items() if v['type'] == 'boundaryEvent'}
    preds = {nid: [] for nid in nodes}
    for fid, s, t in flows:
        if s in nodes and t in nodes:
            preds[t].append(s)

    layer = {}
    def get_layer(nid, seen=None):
        seen = set() if seen is None else seen
        if nid in layer: return layer[nid]
        if nid in seen: return 0
        seen = seen | {nid}
        best = 0
        for p in preds[nid]:
            if p in boundary_owner and boundary_owner[p] == nid:
                continue  # родителя не двигает его граница
            best = max(best, get_layer(p, seen) + 1)
        layer[nid] = best
        return best
    for nid in nodes:
        if nodes[nid]['parent'] is None:
            get_layer(nid)
    for nid in nodes:
        get_layer(nid)
    for b, owner in boundary_owner.items():
        layer[b] = layer[owner]

    part_order = [p.get('id') for p in parts]
    proc_of = {p.get('id'): p.get('processRef') for p in parts}
    if not part_order:
        part_order = list(procs.keys())

    layout_shapes = {}
    layout_edges = []
    y_cursor = 80

    for pid in part_order:
        prid = proc_of.get(pid, pid)
        proc = procs.get(prid)
        pool_nodes = {nid: nd for nid, nd in nodes.items() if nd['proc'] == prid}
        laneSet = proc.find(q(BPMN, 'laneSet')) if proc is not None else None
        lane_ids = [ln.get('id') for ln in laneSet.findall(q(BPMN, 'lane'))] if laneSet is not None else [None]

        # ESP-подпроцессы этого пула (развёрнутые, событийные)
        esps = [nid for nid, nd in pool_nodes.items()
                if nd['type'] == 'subProcess' and nd.get('tbe')
                and any(v['parent'] == nid for v in pool_nodes.values())]
        esp_lane = {}
        for e in esps:
            esp_lane[e] = pool_nodes[e]['lane'] if pool_nodes[e]['lane'] in lane_ids else lane_ids[0]
        esp_kids = {e: [k for k, v in pool_nodes.items() if v['parent'] == e] for e in esps}
        # размеры ESP
        esp_size = {}
        for e in esps:
            n = len(esp_kids[e])
            rows_e = (n + 1) // 2
            half = (n + 1) // 2
            esp_size[e] = (max(1, half) * COL_W + 60, rows_e * ROW_H + 60)
        # свёрнутые подпроцессы: дети не рисуются
        skip_nodes = {k for nid, nd in pool_nodes.items()
                      if nd['type'] == 'subProcess' and not nd.get('tbe')
                      for k, v in pool_nodes.items() if v['parent'] == nid}

        in_lane = {lid: {} for lid in lane_ids}
        for nid, nd in pool_nodes.items():
            if nid in skip_nodes: continue
            if nid in esps: continue
            if nd['parent'] in esps: continue
            lid = nd['lane'] if nd['lane'] in lane_ids else lane_ids[0]
            in_lane[lid].setdefault(layer[nid], []).append(nid)

        max_layer = max([layer[n] for n in pool_nodes] + [0])
        pool_w = POOL_HDR + (max_layer + 2) * COL_W
        for e in esps:
            pool_w = max(pool_w, POOL_HDR + esp_size[e][0] + 60)

        lane_rows = {lid: max([len(in_lane[lid][L]) for L in in_lane[lid]] + [1]) for lid in lane_ids}
        lane_h = {}
        for lid in lane_ids:
            esp_here = [e for e in esps if esp_lane[e] == lid]
            extra = sum(esp_size[e][1] + 40 for e in esp_here)
            lane_h[lid] = max(150, lane_rows[lid] * ROW_H + 50 + extra)

        pool_y = y_cursor
        pool_h = sum(lane_h[lid] for lid in lane_ids) + 20
        layout_shapes[pid] = (POOL_X, pool_y, pool_w, pool_h)

        ly = pool_y + 10
        for lid in lane_ids:
            h = lane_h[lid]
            if lid is not None:
                layout_shapes[lid] = (POOL_X, ly, pool_w, h)
            cx_base = POOL_X + POOL_HDR + 20
            node_pos = {}
            for L in sorted(in_lane[lid]):
                items = sorted(in_lane[lid][L],
                                key=lambda n: 1 if nodes[n]['type'] == 'boundaryEvent' else 0)
                regular = [i for i in items if nodes[i]['type'] != 'boundaryEvent']
                for i, nid in enumerate(items):
                    if nodes[nid]['type'] == 'boundaryEvent':
                        continue
                    w, hh = SIZES[nodes[nid]['type']]
                    node_pos[nid] = (cx_base + L * COL_W, ly + 40 + i * ROW_H)
            # граничные события: по нижней грани родителя, распределить
            by_owner = {}
            for nid, nd in pool_nodes.items():
                if nd['type'] == 'boundaryEvent' and nid in boundary_owner:
                    by_owner.setdefault(boundary_owner[nid], []).append(nid)
            for owner, bs in by_owner.items():
                if owner in node_pos:
                    ox, oy = node_pos[owner]
                    ow, oh = SIZES[nodes[owner]['type']]
                    for i, b in enumerate(sorted(bs)):
                        fx = (i + 1) / (len(bs) + 1)
                        node_pos[b] = (int(ox + ow * fx - 18), oy + oh - 4)
            # ESP внизу дорожки
            esp_y = ly + 40 + lane_rows[lid] * ROW_H + 30
            for e in esps:
                if esp_lane[e] != lid: continue
                ew, eh = esp_size[e]
                bx, by = cx_base, esp_y
                layout_shapes[e] = (bx, by, ew, eh)
                kx, ky = bx + 40, by + 40
                kids = esp_kids[e]
                half = (len(kids) + 1) // 2
                for i, k in enumerate(kids):
                    if i < half:
                        node_pos[k] = (kx + i * COL_W, ky)
                    else:
                        node_pos[k] = (kx + (i - half) * COL_W, ky + ROW_H)
                esp_y += eh + 40
            for nid, (x, y) in node_pos.items():
                w, hh = SIZES[nodes[nid]['type']]
                layout_shapes[nid] = (x, y, w, hh)
            ly += h
        y_cursor = pool_y + pool_h + 60

    # dataObject: рядом с ассоциированным узлом
    for aid, s, t in assoc:
        for x, other in ((s, t), (t, s)):
            if nodes.get(x, {}).get('type') == 'dataObject' and other in layout_shapes:
                ox, oy, ow, oh = layout_shapes[other]
                layout_shapes[x] = (ox + ow + 10, oy + oh + 10, 36, 50)
                break

    def right(nid):
        x, y, w, h = layout_shapes[nid]; return x + w, y + h // 2
    def left(nid):
        x, y, w, h = layout_shapes[nid]; return x, y + h // 2
    def bottom(nid):
        x, y, w, h = layout_shapes[nid]; return x + w // 2, y + h
    def top(nid):
        x, y, w, h = layout_shapes[nid]; return x + w // 2, y
    def center(nid):
        x, y, w, h = layout_shapes[nid]; return x + w // 2, y + h // 2

    for fid, s, t in flows:
        if s not in layout_shapes or t not in layout_shapes: continue
        nd_s = nodes.get(s, {})
        sx, sy = right(s); tx, ty = left(t)
        if nd_s.get('type') == 'boundaryEvent':
            bx, by = bottom(s)
            pts = [(bx, by), (bx, by + 35), (tx - 25, by + 35), (tx - 25, ty), (tx, ty)]
            layout_edges.append((fid, pts)); continue
        if sx < tx - 5:
            if abs(sy - ty) < 5:
                pts = [(sx, sy), (tx, ty)]
            else:
                midx = (sx + tx) // 2
                pts = [(sx, sy), (midx, sy), (midx, ty), (tx, ty)]
        else:
            b1 = bottom(s); b2 = bottom(t)
            low = max(b1[1], b2[1]) + 35
            pts = [b1, (b1[0], low), (b2[0], low), b2]
        layout_edges.append((fid, pts))

    for m in msgflows:
        s, t = m.get('sourceRef'), m.get('targetRef')
        if s not in layout_shapes or t not in layout_shapes: continue
        sb, tt = bottom(s), top(t)
        if sb[1] < tt[1]:
            mid = (sb[1] + tt[1]) // 2
            pts = [sb, (sb[0], mid), (tt[0], mid), tt]
        else:
            st, tb = top(s), bottom(t)
            mid = (st[1] + tb[1]) // 2
            pts = [st, (st[0], mid), (tb[0], mid), tb]
        layout_edges.append((m.get('id'), pts))

    for aid, s, t in assoc:
        if s in layout_shapes and t in layout_shapes:
            layout_edges.append((aid, [center(s), center(t)]))

    di_el = root.find(q(BPMNDI, 'BPMNDiagram'))
    plane = di_el.find(q(BPMNDI, 'BPMNPlane'))
    for child in list(plane):
        plane.remove(child)
    for sid, (x, y, w, h) in layout_shapes.items():
        sh = ET.SubElement(plane, q(BPMNDI, 'BPMNShape'),
                           {'id': 'SH_' + sid, 'bpmnElement': sid, 'isHorizontal': 'true'})
        b = ET.SubElement(sh, q(DC, 'Bounds'))
        b.set('x', str(x)); b.set('y', str(y)); b.set('width', str(w)); b.set('height', str(h))
    for eid, pts in layout_edges:
        e = ET.SubElement(plane, q(BPMNDI, 'BPMNEdge'), {'id': 'ED_' + eid, 'bpmnElement': eid})
        for (x, y) in pts:
            wp = ET.SubElement(e, q(DI, 'waypoint'))
            wp.set('x', str(x)); wp.set('y', str(y))

    tree.write(path, xml_declaration=True, encoding='UTF-8')
    return len(layout_shapes), len(layout_edges)

base = '/workspace/github__Gosha-Horosha__bp1_khoroshcha/bp3/bpmn/'
for f in sorted(os.listdir(base)):
    if f.endswith('.bpmn'):
        ns, ne = layout_file(base + f)
        print(f, 'shapes', ns, 'edges', ne)
