"""Conservative checks against synthetic hex grids. No screenshots or game client."""
import json
from pathlib import Path
import sys
import unittest
EXAMPLES = Path(__file__).resolve().parents[1] / 'examples'
sys.path.insert(0, str(EXAMPLES))
from threat import assess, source, hex_distance
from threat_grid import compare


def caster(**more):
    return dict(dict(id='N', ap=3, cost=1, cd=0, eligible=True, range=[1, 3], d=5, steps=[0, 1, 2, 3]), **more)


def model(**more):
    return dict(dict(body=True, all_sources=True, sources=[caster(after=[[1, 3, True]])]), **more)


def cover(**more):
    return dict(dict(id='guard', kind='occupy', legal=True, safe=True, holds=True, worth=True, cost=1), **more)

class RangeTests(unittest.TestCase):

    def test_cd(self):
        self.assertEqual(source(dict(id='A', cd=1))['status'], 'excluded')
        self.assertEqual(source(caster(cd=None, d=2, clear=True))['status'], 'unknown')

    def test_ap(self):
        self.assertEqual(source(caster(ap=0, d=2, clear=True))['status'], 'excluded')
        self.assertEqual(source(caster(ap=0, cost=0, d=2, clear=True))['status'], 'reachable')

    def test_unknown_ap(self):
        self.assertEqual(source(caster(ap=None, d=2, clear=True))['status'], 'unknown')
        self.assertEqual(source(caster(cost=None, d=2, clear=True))['status'], 'unknown')

    def test_cap(self):
        r = source(caster(d=6))
        self.assertEqual((r['status'], r['outer_cap']), ('excluded', 5))
        self.assertEqual(source(caster())['status'], 'unknown')

    def test_actual_site(self):
        self.assertEqual(source(caster(after=[[1, 3, True]]))['status'], 'reachable')
        self.assertEqual(source(caster(after=[[1, 3, None]]))['status'], 'unknown')

    def test_blocked(self):
        self.assertEqual(source(caster(after=[[1, 3, False]], complete=True))['status'], 'excluded')
        self.assertEqual(source(caster(after=[[1, 3, False]]))['status'], 'unknown')

    def test_no_remaining_ap(self):
        self.assertEqual(source(caster(after=[[0, 2, True]], complete=True))['status'], 'excluded')

    def test_full_action(self):
        self.assertEqual(source(caster(cost=3, d=4))['status'], 'excluded')
        self.assertEqual(source(caster(cost=3, d=3, clear=True))['status'], 'reachable')

    def test_inner_floor(self):
        self.assertEqual(source(caster(range=[3, 5], cost=3, d=1))['status'], 'excluded')

    def test_no_move_info(self):
        self.assertEqual(source(caster(d=7, steps=None))['status'], 'unknown')

    def test_bad_step_model(self):
        for change in (dict(steps=[0, 2, 1, 4]), dict(ap=4), dict(cost=True), dict(steps=[0, 1]), dict(after=[[2, 2, True]]), dict(d=700), dict(range=[3, 2]), dict(land_seen=[4, 4]), dict(ap=1, after=[[2, 3, True]])):
            with self.assertRaises(ValueError):
                source(caster(**change))

    def test_axial(self):
        self.assertEqual(hex_distance([0, 0], [3, -3]), 3)
        self.assertEqual(hex_distance([0, 0], [3, 3]), 6)
        self.assertEqual(source(caster(d=[3, 2], after=[[1, [2, 1], True]]), [0, 0])['status'], 'reachable')
        with self.assertRaises(ValueError):
            source(caster(d=[727, 342]), [0, 0])

    def test_free_move(self):
        self.assertEqual(source(caster(steps=[2, 3, 4, 5], cost=3, after=[[3, 3, True]]))['status'], 'reachable')

    def test_target(self):
        self.assertEqual(source(caster(eligible=None, d=2, clear=True))['status'], 'unknown')
        self.assertEqual(source(caster(eligible=False, d=2, clear=True))['status'], 'excluded')

    def test_synthetic_open_hexes(self):
        cases = 0
        for ap in range(4):
            for cost in range(4):
                for bounds in ([0, 0], [1, 2], [2, 3]):
                    for q in range(-4, 5):
                        for r in range(-4, 5):
                            target = [q, r]
                            d = hex_distance([0, 0], target)
                            reachable = []
                            for a in range(-ap, ap + 1):
                                for b in range(-ap, ap + 1):
                                    walked = hex_distance([a, b], [0, 0])
                                    if 0 < walked <= ap:
                                        reachable.append([ap - walked, [a, b], True])
                            u = caster(ap=ap, cost=cost, d=[0, 0], range=bounds, clear=True, complete=True, after=reachable)
                            expected = ap >= cost and bounds[0] - (ap - cost) <= d <= bounds[1] + (ap - cost)
                            self.assertEqual(source(u, target)['status'], 'reachable' if expected else 'excluded')
                            cases += 1
        self.assertEqual(cases, 3888)

class DecisionTests(unittest.TestCase):

    def test_mixed(self):
        self.assertEqual(assess(model(sources=[caster(cd=1), caster(id='J', d=2, clear=True)]))['risk'], 'reachable')

    def test_unseen(self):
        self.assertEqual(assess(model(sources=[caster(cd=1)], all_sources=False))['risk'], 'unknown')
        self.assertEqual(assess(model(sources=[caster(cd=1)]))['advice'], 'skip')

    def test_unconfirmed(self):
        self.assertEqual(assess(model(body=None, options=[cover()]))['advice'], 'verify_body')
        self.assertEqual(assess(model(body=False, options=[cover()]))['advice'], 'no_body')
        self.assertEqual(assess(model(denied=True, options=[cover()]))['advice'], 'already_denied')

    def test_no_unsafe(self):
        for bad in [dict(safe=False), dict(legal=False), dict(holds=None), dict(worth=False), dict(cost=None)]:
            self.assertEqual(assess(model(options=[cover(**bad)]))['advice'], 'review_denial')

    def test_incidental(self):
        self.assertEqual(assess(model(sources=[caster()], options=[cover()]))['advice'], 'verify')
        self.assertEqual(assess(model(sources=[caster()], options=[cover(cost=0)]))['advice'], 'occupy')

    def test_consume(self):
        opts = [cover(), cover(id='ritual', kind='consume', cost=0)]
        self.assertEqual(assess(model(options=opts))['advice'], 'consume')
        opts[0]['cost'] = 0
        self.assertEqual(assess(model(options=opts))['advice'], 'choose')

    def test_duplicate(self):
        with self.assertRaises(ValueError):
            assess(model(sources=[caster(), caster()]))
        with self.assertRaises(ValueError):
            assess(model(options=[cover(), cover()]))

    def test_input_only(self):
        with self.assertRaises(ValueError):
            assess(model(commit=True))

class Grid(unittest.TestCase):

    def setUp(self):
        self.case = json.loads((EXAMPLES / 'threat_example.json').read_text('utf8'))

    def test_three_cases(self):
        targets = compare(self.case)['targets']
        self.assertEqual([(i, r['risk'], r['advice']) for i, r in targets.items()], [('甲', 'reachable', 'consume'), ('乙', 'excluded', 'skip'), ('丙', 'unknown', 'verify')])

    def test_unseen(self):
        self.case['all_sources'] = False
        self.assertEqual(compare(self.case)['targets']['乙']['risk'], 'unknown')

    def test_check_not_propagated(self):
        del self.case['sources'][0]['checks']['甲']
        self.assertEqual(compare(self.case)['targets']['甲']['risk'], 'unknown')

    def test_bad_ap(self):
        self.case['sources'][0]['after'][0][0] = 2
        with self.assertRaises(ValueError):
            compare(self.case)

    def test_wrong_geometry_same_target_distance(self):
        self.case['sources'][0]['after'] = [[1, [10, 0]]]
        with self.assertRaises(ValueError):
            compare(self.case)

    def test_missing_checks(self):
        self.case['sources'][0]['checks']['甲'].pop()
        with self.assertRaises(ValueError):
            compare(self.case)

    def test_new_target(self):
        self.case['targets'].append(dict(id='丁', hex=[-2, 0], body=True))
        self.assertEqual(compare(self.case)['targets']['丁']['risk'], 'unknown')

    def test_duplicate(self):
        self.case['targets'][1]['id'] = '甲'
        with self.assertRaises(ValueError):
            compare(self.case)
if __name__ == '__main__':
    unittest.main()
