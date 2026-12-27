"""The ground around the SRV, kept in the coordinates of the SRV's own position."""
import math
import unittest
from array import array

from elite_access.srv.ground import Grid, Ground, HeightField, Pose, fit_turn

# A made-up turn between the two systems: the grid's x, y and z as seen in the coordinates of the pose, 37 degrees about a tilted up.
_UP = (0.36, 0.48, 0.80)
_A = tuple(c / math.hypot(0.8, 0.6) for c in (0.8, -0.6, 0.0))
_B = (_A[1] * _UP[2] - _A[2] * _UP[1], _A[2] * _UP[0] - _A[0] * _UP[2], _A[0] * _UP[1] - _A[1] * _UP[0])
_C, _S = math.cos(math.radians(37)), math.sin(math.radians(37))
_X = tuple(_C * a + _S * b for a, b in zip(_A, _B))
_Z = (_X[1] * _UP[2] - _X[2] * _UP[1], _X[2] * _UP[0] - _X[0] * _UP[2], _X[0] * _UP[1] - _X[1] * _UP[0])
_AWAY = (5000.0, -3000.0, 700.0)


def level(x, z):
    return 0.0


def turned(v):
    return tuple(v[0] * a + v[1] * u + v[2] * c for a, u, c in zip(_X, _UP, _Z))


def pose(x, z, *, origin=(0.0, 0.0, 0.0), h=level, nose=(1.0, 0.0), speed=10.0, up=0.0, entity=1):
    """The SRV at a point of the ground. The first two numbers never move, ``origin`` is what the game moves."""
    y = h(x, z) + up
    at = tuple(a + b for a, b in zip(turned((x, y, z)), _AWAY))
    return Pose(entity=entity, position=at, nose=turned((nose[0], 0.0, nose[1])), up=_UP, forward_ms=speed,
                place=tuple(a - o for a, o in zip((x, y, z), origin)))


def grid(h, *, middle=(0.0, 0.0), origin=(0.0, 0.0, 0.0), step=2.5, left=None, address=0x1000):
    points = array('f')
    for i in range(81):
        for k in range(81):
            x, z = middle[0] + (i - 40) * step, middle[1] + (k - 40) * step
            points.extend((x - origin[0], h(x, z) - origin[1], z - origin[2]))
    return Grid(address, points, left)


def grids(h, origin=(0.0, 0.0, 0.0)):
    return [grid(h, middle=(a, b), origin=origin, address=0x1000 + n) for n, (a, b) in enumerate(
        (a, b) for a in (-100, 100) for b in (-100, 100))]


def known_ground(slope=0.0):
    """Ground that rises along x, with the SRV at 1.2 meters."""
    def h(x, z):
        return slope * x
    ground = Ground()
    ground.feed_pose(pose(0, 0, h=h))
    for one in grids(h):
        ground.feed_grid(one)
    ground.feed_pose(pose(1.2, 0, h=h))
    return ground


def rise(view, way):
    return view.field.height(view.x + view.dx * way, view.z + view.dz * way) - view.field.height(view.x, view.z)


class TurnTests(unittest.TestCase):
    def test_two_poses_one_meter_apart_give_the_turn(self):
        turn = fit_turn(pose(0, 0), pose(1, 0))
        for got, want in zip(turn.point(pose(30, 40).position), pose(30, 40).place):
            self.assertAlmostEqual(got, want, places=2)

    def test_the_turn_holds_on_a_slope(self):
        def h(x, z):
            return 0.4 * x
        turn = fit_turn(pose(0, 0, h=h), pose(2, 1, h=h))
        for got, want in zip(turn.point(pose(30, 40, h=h).position), pose(30, 40, h=h).place):
            self.assertAlmostEqual(got, want, places=2)

    def test_too_close_or_across_an_origin_move_gives_nothing(self):
        self.assertIsNone(fit_turn(pose(0, 0), pose(0.5, 0)))
        self.assertIsNone(fit_turn(pose(0, 0), pose(5, 0, origin=(200, 0, 0))))


class HeightFieldTests(unittest.TestCase):
    def test_height_between_points(self):
        for step in (2.0, 2.5, 3.0):
            with self.subTest(step=step):
                field = HeightField()
                field.add(grid(lambda x, z: 0.5 * x, step=step))
                self.assertAlmostEqual(field.height(10.3, 4.7), 5.15, delta=0.3)
                self.assertIsNone(field.height(5000, 0))

    def test_broken_points_are_left_out(self):
        field = HeightField()
        points = array('f', (0, 1, 0, 2, 1, 0, 0, 1, 2, 2, 1, 2, 1, math.nan, 1, 1, 1e30, 1, math.inf, 0, 0))
        field.add(Grid(1, points))
        self.assertAlmostEqual(field.height(1, 1), 1.0, places=3)


class GroundTests(unittest.TestCase):
    def test_nothing_is_known_before_one_meter(self):
        ground = Ground()
        self.assertTrue(ground.feed_pose(pose(0, 0)))
        for one in grids(level):
            ground.feed_grid(one)
        ground.feed_pose(pose(0.3, 0))
        self.assertIsNone(ground.view())
        self.assertFalse(ground.feed_pose(pose(1.2, 0)))
        view = ground.view()
        self.assertAlmostEqual(view.x, 1.2, places=2)
        self.assertAlmostEqual(view.dx, 1.0, places=3)
        self.assertAlmostEqual(view.dz, 0.0, places=3)

    def test_ground_that_is_not_read_is_not_known(self):
        ground = Ground()
        for x in (0, 2, 4):
            ground.feed_pose(pose(x, 0))
        self.assertIsNone(ground.view())

    def test_all_grids_are_enough_when_the_ground_ahead_is_not_there(self):
        ground = Ground()
        ground.feed_pose(pose(0, 0))
        ground.feed_grid(grid(level, left=1))
        ground.feed_pose(pose(2, 0))
        self.assertIsNone(ground.view())
        ground.feed_grid(grid(level, left=0))
        ground.feed_pose(pose(3, 0))
        self.assertIsNotNone(ground.view())

    def test_old_ground_stays_until_the_new_one_is_there(self):
        def h(x, z):
            return 0.2 * x
        moved = (200, 0, 0)
        ground = known_ground(slope=0.2)
        self.assertTrue(ground.feed_pose(pose(3, 0, h=h, origin=moved)))
        self.assertAlmostEqual(rise(ground.view(), 20), 4.0, delta=0.4)
        before = ground.view().field
        for one in grids(h, origin=moved):
            ground.feed_grid(one)
        self.assertIs(ground.view().field, before)
        self.assertFalse(ground.feed_pose(pose(4.5, 0, h=h, origin=moved)))
        self.assertIsNot(ground.view().field, before)
        self.assertAlmostEqual(ground.view().x, 4.5 - 200, places=1)
        self.assertAlmostEqual(rise(ground.view(), 20), 4.0, delta=0.4)

    def test_moved_origin_while_standing_keeps_the_old_ground(self):
        ground = known_ground(slope=0.2)
        for _ in range(20):
            ground.feed_pose(pose(1.2, 0, origin=(200, 0, 0)))
        self.assertIsNotNone(ground.view())

    def test_an_origin_that_moves_with_the_step_is_noticed(self):
        """Both steps have the same length, but not the same direction."""
        ground = known_ground()
        self.assertTrue(ground.feed_pose(pose(6.2, 0, origin=(10, 0, 0))))

    def test_another_srv_or_a_leap_starts_anew(self):
        for after in (pose(3, 0, entity=2), pose(900, 0, origin=(700, 0, 0))):
            ground = known_ground()
            self.assertTrue(ground.feed_pose(after))
            self.assertIsNone(ground.view())

    def test_forget(self):
        ground = known_ground()
        ground.forget()
        self.assertIsNone(ground.view())


if __name__ == '__main__':
    unittest.main()
