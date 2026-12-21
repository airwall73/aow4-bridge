"""One-window comparison of several specified hexes. No screen-coordinate projection."""
import argparse, json
from pathlib import Path
from threat import need, assess, point, integer, tri, checked_keys


def compare(board):
    checked_keys(board, 'targets sources all_sources')
    targets = board.get('targets')
    casters = board.get('sources')
    need(type(targets) is list and 1 <= len(targets) <= 128 and (type(casters) is list) and (len(casters) <= 64), 'target or caster count')
    need(tri(board.get('all_sources')), 'all_sources')
    ids = set()
    for t in targets:
        checked_keys(t, 'id hex body denied options')
        name = t.get('id')
        need(type(name) is str and name and (name not in ids), 'target name')
        ids.add(name)
        need(point(t.get('hex')), 'target must be axial')
    ready = {}
    result = {}
    for c in casters:
        checked_keys(c, 'id ap cost cd range steps complete origin after checks')
        need(point(c.get('origin')), 'source hex')
        landings = c.get('after', [])
        need(type(landings) is list and len(landings) <= 1000, 'launch cells')
        seen = set()
        for q in landings:
            need(type(q) is list and len(q) == 2 and integer(q[0], 3) and point(q[1]), 'launch [AP left,hex]')
            need(tuple(q[1]) not in seen, 'duplicate landing')
            seen.add(tuple(q[1]))
        checks = c.get('checks', {})
        need(type(checks) is dict and (not set(checks) - ids), 'unrecognised target')
        for marks in checks.values():
            need(type(marks) is list and len(marks) == 2 + len(landings) and all((tri(x) for x in marks)), 'checks must have [eligible, clear here, clear after each move]')
    for t in targets:
        key = t['id']
        pool = []
        for c in casters:
            moved = c.get('after', [])
            marks = c.get('checks', {}).get(key, [None] * (len(moved) + 2))
            item = {k: v for k, v in c.items() if k not in ('origin', 'after', 'checks')}
            item.update(d=c['origin'], eligible=marks[0], clear=marks[1], after=[[ap, p, clear] for (ap, p), clear in zip(moved, marks[2:])])
            pool.append(item)
        scenario = dict(target=t['hex'], sources=pool, body=t.get('body'), denied=t.get('denied'), options=t.get('options', []), all_sources=board.get('all_sources'))
        result[key] = assess(scenario)
        for src in result[key]['sources']:
            row = ready.setdefault(src['id'], dict(reachable=[], excluded=[], unknown=[]))
            row[src['status']].append(key)
            for k in ('inner_floor', 'outer_cap', 'move_cap'):
                if k in src:
                    row[k] = src[k]
    return dict(by_source=ready, targets=result, independent_targets=True)
if __name__ == '__main__':
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument('scenario', type=Path)
    ap.add_argument('--full', action='store_true')
    args = ap.parse_args()
    try:
        result = compare(json.loads(args.scenario.read_text('utf-8-sig')))
        if not args.full:
            result['targets'] = {k: [z['risk'], z['advice']] for k, z in result['targets'].items()}
        print(json.dumps(result, ensure_ascii=False, separators=(',', ':')))
    except (TypeError, ValueError, OSError) as exc:
        ap.error(str(exc))
