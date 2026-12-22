"""LIQ-18 §3: the LIQ-14 wall as exact curves and as points.

``DivergingWall.radius`` and ``slope`` and the walls' own volumes and areas are
verified in ``test_nozzle_contour.py``; here they check the outline.
"""

from __future__ import annotations

import math

import pytest

from rocketforge.engineering.nozzle_contour import (
    Curve,
    bell_wall,
    conical_wall,
    converging_wall,
    wall_points,
    wall_segments,
)

DEG = math.pi / 180.0
RT = 0.06


def ahead(radius=1.0, volume=4.0e-3, angle=30.0 * DEG):
    return converging_wall(RT, volume, 4.0, angle, radius)


def bell(radius=0.4):
    return bell_wall(RT, 40.0, 0.8, radius, 31.0 * DEG, 8.0 * DEG)


def outline(a, b):
    segments = wall_segments(a, b)
    return segments, wall_points(segments, RT)


def test_the_segments_of_a_whole_wall_join_end_to_end():
    a, b = ahead(), bell()
    segments, points = outline(a, b)
    assert [(s.name, s.curve) for s in segments] == [
        ("cylinder", Curve.LINE), ("converging cone", Curve.LINE), ("throat arc, ahead", Curve.ARC),
        ("throat arc, behind", Curve.ARC), ("nozzle parabola", Curve.PARABOLA)]
    for one, two in zip(segments, segments[1:]):
        assert one.end == pytest.approx(two.start, abs=1e-15)
    assert segments[0].start == (-a.length, 2.0 * RT)
    assert segments[2].end == segments[3].start == (0.0, RT)
    assert segments[-1].end == pytest.approx((b.length, RT * math.sqrt(40.0)), rel=1e-15)
    assert [p.x for p in points] == sorted({p.x for p in points})
    assert (points[0].x, points[0].r) == segments[0].start
    assert (points[-1].x, points[-1].r) == segments[-1].end


def test_every_joint_is_a_point_with_the_slope_behind_it():
    segments, points = outline(ahead(), bell())
    at = {(p.x, p.r): p for p in points}
    for segment in segments:
        point = at[segment.start]
        assert point.segment == segment.name
        assert point.slope == pytest.approx(segment.at(0.0)[2], abs=1e-15)
    assert at[segments[1].start].slope == pytest.approx(-math.tan(30.0 * DEG))
    assert at[(0.0, RT)].slope == pytest.approx(0.0, abs=1e-15)
    assert points[-1].slope == pytest.approx(math.tan(8.0 * DEG))


@pytest.mark.parametrize("wall", [bell(), bell(0.0), conical_wall(RT, 25.0, 15.0 * DEG, 0.5),
                                  conical_wall(RT, 25.0, 15.0 * DEG, 0.0)])
def test_the_points_lie_on_the_diverging_wall(wall):
    _segments, points = outline(None, wall)
    assert len(points) > 20
    for p in points[1:-1]:
        assert p.r == pytest.approx(wall.radius(p.x), rel=1e-12)
        assert p.slope == pytest.approx(wall.slope(p.x), rel=1e-9)


def test_the_points_enclose_the_chamber_volume_and_its_wall_area():
    a = ahead()
    _segments, points = outline(a, None)
    volume = area = 0.0
    for p, q in zip(points, points[1:]):
        h = q.x - p.x
        volume += math.pi * h * (p.r ** 2 + p.r * q.r + q.r ** 2) / 3.0
        area += math.pi * (p.r + q.r) * math.hypot(h, q.r - p.r)
    assert volume == pytest.approx(4.0e-3, rel=1e-5)       # chords of a one-degree arc
    assert area == pytest.approx(a.wall_area, rel=1e-5)


def test_the_arc_is_a_circle_and_the_parabola_has_its_control_point():
    segments, points = outline(ahead(0.7), bell(0.4))
    for name, radius in (("throat arc, ahead", 0.7 * RT), ("throat arc, behind", 0.4 * RT)):
        arc = next(s for s in segments if s.name == name)
        assert arc.radius == pytest.approx(radius)
        assert arc.middle == pytest.approx((0.0, RT + radius))
        on_it = [p for p in points if p.segment == name]
        assert len(on_it) >= 30
        assert all(math.dist((p.x, p.r), arc.middle) == pytest.approx(radius, rel=1e-12) for p in on_it)
    curve = segments[-1]
    (xa, ra), (xb, rb), (xc, rc) = curve.start, curve.middle, curve.end
    assert math.atan2(rb - ra, xb - xa) == pytest.approx(31.0 * DEG)
    assert math.atan2(rc - rb, xc - xb) == pytest.approx(8.0 * DEG)


@pytest.mark.parametrize("a, b", [(ahead(), bell()), (ahead(0.2), bell(3.0)),
                                  (ahead(), conical_wall(RT, 60.0, 12.0 * DEG, 1.5))])
def test_no_step_is_long_and_none_turns_the_wall_by_more_than_a_degree(a, b):
    segments, points = outline(a, b)
    corners = {s.start for s in segments}
    for p, q in zip(points, points[1:]):
        assert math.dist((p.x, p.r), (q.x, q.r)) <= 0.1 * RT * (1.0 + 1e-9)
        if (q.x, q.r) not in corners:
            assert abs(math.atan(q.slope) - math.atan(p.slope)) <= DEG * (1.0 + 1e-6)


def test_what_has_no_length_is_not_a_segment():
    sharp, _points = outline(ahead(0.0), bell(0.0))
    assert [s.name for s in sharp] == ["cylinder", "converging cone", "nozzle parabola"]
    # the smallest volume that holds the converging section: no cylinder
    solid = 4.0e-3 - ahead().cylinder_length * math.pi * 4.0 * RT ** 2
    bare = ahead(volume=solid * (1.0 + 1e-15))
    segments, points = outline(bare, None)
    assert [s.name for s in segments] == ["converging cone", "throat arc, ahead"]
    assert points[0].x == pytest.approx(-bare.length)
    assert outline(None, None) == ((), ())
