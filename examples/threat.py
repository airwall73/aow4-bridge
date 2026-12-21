"""Conservative one-activation reach test. Offline advice only, never feeds commands."""
import argparse, json
from pathlib import Path


def need(ok, reason):
    if not ok:
        raise ValueError(reason)


def integer(x, maximum=512):
    return type(x) is int and 0 <= x <= maximum


def point(q):
    return type(q) is list and len(q) == 2 and all((type(i) is int and abs(i) <= 256 for i in q))


def hex_distance(a, b):
    need(point(a) and point(b), 'axial hex coordinates required')
    x, y = (a[0] - b[0], a[1] - b[1])
    return max(abs(x), abs(y), abs(x + y))


def distance(q, target):
    if type(q) is list:
        return hex_distance(q, target)
    need(q is None or integer(q), 'distance must be hexes, not pixels')
    return q


def tri(x):
    return x is None or type(x) is bool


def checked_keys(d, fields):
    need(type(d) is dict and (not set(d) - set(fields.split())), 'unexpected input field')


def source(x, target=None):
    """All AP and cooldown values refer to the window of interest, never a prior hover."""
    checked_keys(x, 'id ap cost cd eligible range d clear steps after complete')
    name = x.get('id')
    need(type(name) is str and 0 < len(name) <= 80, 'source id')
    ap = x.get('ap')
    cost = x.get('cost')
    cd = x.get('cd')
    allowed = x.get('eligible')
    for k in (ap, cost):
        need(k is None or integer(k, 3), 'AP or AP cost')
    need(cd is None or integer(cd), 'remaining cooldown')
    clear = x.get('clear')
    complete = x.get('complete', False)
    need(tri(allowed) and tri(clear) and (type(complete) is bool), 'ability, line, complete flags')
    rg = x.get('range')
    need(rg is None or (type(rg) is list and len(rg) == 2 and all((integer(i, 128) for i in rg)) and (rg[0] <= rg[1])), 'range must be [min,max] in hexes')
    d = distance(x.get('d'), target)
    steps = x.get('steps')
    if steps is not None:
        need(type(steps) is list and len(steps) == 4 and all((integer(k, 128) for k in steps)) and (steps == sorted(steps)), 'steps must be certified nondecreasing displacement caps for spending 0..3 AP')
    launches = [(ap, d, clear)]
    after = x.get('after', [])
    need(type(after) is list and len(after) <= 1000, 'after')
    for q in after:
        need(type(q) is list and len(q) == 3 and integer(q[0], 3) and tri(q[2]), 'launch [AP left,distance,clear]')
        left = q[0]
        dist = distance(q[1], target)
        need(dist is not None, 'missing launch distance')
        if ap is not None:
            need(left <= ap, 'movement contradicts AP budget')
            if steps and d is not None:
                moved = hex_distance(x['d'], q[1]) if point(x.get('d')) and point(q[1]) else abs(d - dist)
                need(moved <= steps[ap - left], 'launch contradicts displacement cap')
        launches.append((left, dist, q[2]))
    result = dict(id=name, d=d)

    def end(status, reason, **k):
        return {**result, 'status': status, 'reason': reason, **k}
    if allowed is False:
        return end('excluded', '技能或目标条件不成立')
    if cd is not None and cd > 0:
        return end('excluded', '施法时仍在冷却')
    if ap is not None and cost is not None and (ap < cost):
        return end('excluded', '可用行动点不足')
    extra = None
    if ap is not None and cost is not None and steps:
        extra = steps[ap - cost]
        result['move_cap'] = extra
        if rg:
            result['outer_cap'] = rg[1] + extra
            result['inner_floor'] = max(0, rg[0] - extra)
    if rg and d is not None:
        result['min_displacement'] = max(0, d - rg[1], rg[0] - d)
        if extra is not None and result['min_displacement'] > extra:
            return end('excluded', '保留施法行动点后，最大位移仍不足')
    missing = []
    for value, label in [(ap, '本次可用AP'), (cost, '施法AP'), (cd, '施法时剩余冷却'), (rg, '施法最小和最大距离'), (allowed, '技能可用及目标资格')]:
        if value is None:
            missing.append(label)
    possible = []
    inconclusive = False
    for left, dist, path in launches:
        if left is not None and cost is not None and (left < cost):
            continue
        if path is False:
            continue
        if rg and dist is not None and (not rg[0] <= dist <= rg[1]):
            continue
        if path is True and dist is not None and (rg is not None) and (left is not None) and (cost is not None):
            possible.append((left, dist))
        else:
            inconclusive = True
    if possible:
        left, dist = max(possible, key=lambda u: (u[0], -u[1]))
        result['witness'] = {'ap_left': left, 'distance': dist}
        if not missing:
            return end('reachable', '有明确的合法施法位，距离、AP、冷却及目标条件均通过')
    elif (complete or extra == 0) and (not inconclusive):
        return end('excluded', '已覆盖的所有施法位均不合法')
    if not possible:
        if d is None:
            missing.append('起点到目标的格数')
        if any((p is None and (not rg or dist is None or rg[0] <= dist <= rg[1]) for _, dist, p in launches)):
            missing.append('对应位点施法线路')
        if not complete and extra != 0:
            missing.append('保留施法AP后的实际可达位')
    return end('unknown', '仍缺证据', missing=list(dict.fromkeys(missing)))


def validate_plan(q):
    checked_keys(q, 'target body all_sources sources denied options')
    if q.get('target') is not None:
        need(point(q['target']), 'target must use axial hexes')
    for k in ('body', 'all_sources', 'denied'):
        need(tri(q.get(k)), 'body/all_sources/denied')
    need(type(q.get('sources')) is list and len(q['sources']) <= 64, 'sources')
    acts = q.get('options', [])
    need(type(acts) is list and len(acts) <= 64, 'options')
    for a in acts:
        checked_keys(a, 'id kind legal safe holds worth cost')
        need(type(a.get('id')) is str and 0 < len(a['id']) <= 80 and (a.get('kind') in ('occupy', 'consume')), 'option id/kind')
        for k in ('legal', 'safe', 'holds', 'worth'):
            need(tri(a.get(k)), 'option guards')
        need(a.get('cost') is None or integer(a['cost'], 10000), 'relative opportunity cost')
    need(len(set((a['id'] for a in acts))) == len(acts), 'duplicate option')


def assess(q):
    validate_plan(q)
    views = [source(x, q.get('target')) for x in q['sources']]
    need(len(set((r['id'] for r in views))) == len(views), 'duplicate caster ID')
    status = [r['status'] for r in views]
    if 'reachable' in status:
        risk = 'reachable'
    elif q.get('all_sources') is True and all((k == 'excluded' for k in status)):
        risk = 'excluded'
    else:
        risk = 'unknown'
    out = dict(risk=risk, sources=views)

    def finish(code, why, **extra):
        return {**out, 'advice': code, 'why': why, **extra}
    if q.get('denied') is True:
        return finish('already_denied', '已经消耗或可确认封住至敌方施法结束')
    if q.get('body') is not True:
        if q.get('body') is False:
            return finish('no_body', '本格没有可处置的尸体')
        return finish('verify_body', '先确认该格确有尸体及其身份')
    if risk == 'excluded':
        return finish('skip', '已核齐所有来源，本次行动无可达复活位')
    options = []
    for a in q.get('options', []):
        if not (a.get('legal') is True and a.get('safe') is True and (a.get('worth') is True)):
            continue
        if a['kind'] == 'occupy' and a.get('holds') is not True:
            continue
        if a.get('cost') is None:
            continue
        if risk == 'unknown' and a['cost'] > 0:
            continue
        options.append(a)
    if options:
        best = min((a['cost'] for a in options))
        tied = [a for a in options if a['cost'] == best]
        info = '仅限无额外代价的顺路处置' if risk == 'unknown' else '已知可复活，优先选安全且机会成本最低的处置'
        return finish(tied[0]['kind'] if len(tied) == 1 else 'choose', info, candidates=[[a['id'], a['kind']] for a in tied])
    if risk == 'reachable':
        return finish('review_denial', '复活可达，尚无已核实安全且值得的处置，先评估打断施法者')
    return finish('verify', '暂不专门调兵占尸，补查未知来源或可达条件', roster_incomplete=q.get('all_sources') is not True)


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument('value', nargs='?')
    ap.add_argument('--file', type=Path)
    args = ap.parse_args()
    if bool(args.value) == bool(args.file):
        ap.error('supply one JSON object, list or --file')
    try:
        data = json.loads(args.file.read_text('utf-8-sig') if args.file else args.value)
        records = data if isinstance(data, list) else [data]
        need(1 <= len(records) <= 1000, 'batch size')
        result = []
        for row in records:
            result.append(assess(row))
        print(json.dumps(result if isinstance(data, list) else result[0], ensure_ascii=False, separators=(',', ':')))
    except (ValueError, KeyError, OSError, TypeError) as ex:
        ap.error(str(ex))
if __name__ == '__main__':
    main()
