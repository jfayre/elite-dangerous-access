"""The way through a hangar on foot, with the places measured at Coelho Station on 28 December 2026."""
from __future__ import annotations

import math
import unittest

from elite_access.foot.walk import GATE, LIFT, LOBBY, SHIP, DistanceCalls, FootPose, Thing, legs
from elite_access.vectors import cross

UP = (math.sqrt(3) / 2, -0.5, 0.0)
ACROSS = cross(UP, (0.0, 0.0, 1.0))  # to the right of somebody who looks at the gate
BOARDING = Thing(SHIP, 1, (0.0, 0.0, 0.0))
GATE_AT, LOBBY_AT = Thing(GATE, 2, (0.0, 0.0, 29.5)), Thing(LOBBY, 3, (0.0, 0.0, 35.5))
LEFT_LIFT, RIGHT_LIFT = Thing(LIFT, 4, (2.7, 0.7, 61.0)), Thing(LIFT, 5, (0.7, -2.7, 61.0))
HANGAR = (BOARDING, GATE_AT, LOBBY_AT, LEFT_LIFT, RIGHT_LIFT)


def at(along, side=0.0, turned=0.0):
    """Somebody this far towards the gate and to the right, turned to the right by so many degrees."""
    turn = math.radians(turned)
    ahead = tuple(math.sin(turn) * a + math.cos(turn) * z for a, z in zip(ACROSS, (0.0, 0.0, 1.0)))
    return FootPose(9, tuple(side * a + along * z for a, z in zip(ACROSS, (0.0, 0.0, 1.0))), UP, ahead)


class WayTests(unittest.TestCase):
    def test_the_gate_is_straight_ahead_at_the_start(self):
        leg = legs(at(0), HANGAR, {})[GATE]
        self.assertAlmostEqual(leg.azimuth_deg, 0.0, 3)
        self.assertAlmostEqual(leg.left_m, 29.5, 3)

    def test_who_turns_right_has_the_gate_on_the_left(self):
        self.assertAlmostEqual(legs(at(0, turned=40), HANGAR, {})[GATE].azimuth_deg, -40.0, 3)

    def test_the_lift_is_reached_through_the_middle_of_the_gate(self):
        leg = legs(at(10, side=10), HANGAR, {})[LIFT]
        first, second = leg.points[:2]
        self.assertTrue(20 < first[2] < 29.5 < second[2])
        self.assertAlmostEqual(math.hypot(*first[:2]), 0.0, 3)
        self.assertLess(leg.azimuth_deg, -20)
        self.assertAlmostEqual(leg.left_m, math.hypot(10, 17.5) + 4 + math.dist((0, 0, 31.5), leg.points[2]), 3)

    def test_the_same_way_back(self):
        leg = legs(at(55, side=-6, turned=180), HANGAR, {})[SHIP]
        self.assertTrue(leg.points[0][2] > 29.5 > leg.points[1][2] > leg.points[2][2])

    def test_on_the_same_side_of_the_gate_the_way_is_straight(self):
        self.assertEqual(len(legs(at(20, side=8), HANGAR, {})[SHIP].points), 1)

    def test_right_in_the_gate_it_leads_on_and_not_back(self):
        for along in (28.0, 29.4, 29.6, 31.0):
            leg = legs(at(along), HANGAR, {})[LIFT]
            self.assertLess(abs(leg.azimuth_deg), 20, along)

    def test_without_a_lobby_nobody_knows_which_way_the_gate_faces(self):
        self.assertEqual(len(legs(at(0), (BOARDING, GATE_AT, LEFT_LIFT), {})[LIFT].points), 1)

    def test_a_lift_stays_chosen_until_another_is_clearly_nearer(self):
        before = {}
        chosen = []
        for side in (0.1, -0.1, 0.1, -0.1):
            legs(at(50, side=side), HANGAR, before)
            chosen.append(before[LIFT])
        self.assertEqual(len(set(chosen)), 1)
        legs(at(59, side=6), HANGAR, before)
        self.assertEqual(before[LIFT], RIGHT_LIFT.entity)
        legs(at(59, side=-6), HANGAR, before)
        self.assertEqual(before[LIFT], LEFT_LIFT.entity)

    def test_height_does_not_count(self):
        high = Thing(GATE, 2, tuple(p + 3 * u for p, u in zip(GATE_AT.place, UP)))
        self.assertAlmostEqual(legs(at(0), (high,), {})[GATE].left_m, 29.5, 3)

    def test_the_lobby_is_not_offered(self):
        self.assertEqual(set(legs(at(0), HANGAR, {})), {SHIP, GATE, LIFT})


class DistanceTests(unittest.TestCase):
    def walk(self, start, *distances):
        calls = DistanceCalls()
        calls.start(start)
        return [said for d in distances if (said := calls.call(d)) is not None]

    def test_each_step_once_on_the_way(self):
        self.assertEqual(self.walk(60, *(60 - 0.6 * i for i in range(100))), [50, 40, 30, 20, 10, 5])

    def test_what_is_behind_at_the_start_is_not_said(self):
        self.assertEqual(self.walk(35, 35, 34, 31, 29.9, 22), [30])

    def test_standing_on_a_step_does_not_repeat_it(self):
        self.assertEqual(self.walk(25, 20.1, 19.9, 20.2, 19.8, 20.3, 19.9), [20])

    def test_after_going_back_it_comes_again(self):
        self.assertEqual(self.walk(25, 19, 28, 19), [20, 20])

    def test_a_jump_over_several_steps_says_only_the_last(self):
        self.assertEqual(self.walk(60, 18), [20])


if __name__ == '__main__':
    unittest.main()
