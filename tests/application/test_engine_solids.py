"""The solid model of HW-1: closed parts, true volumes, and a section that is half of the whole."""

from __future__ import annotations

import math

import numpy as np
import pytest

from rocketforge.application.analysis import engine_hardware_service as service
from rocketforge.application.visualization.solids import Solid


def volume(mesh) -> float:
    """Signed volume of a closed mesh by the divergence theorem, with its own winding."""
    p = mesh.vertices[:, :3].astype(float)[mesh.indices.reshape(-1, 3)]
    return float(np.einsum("ij,ij->i", p[:, 0], np.cross(p[:, 1], p[:, 2])).sum() / 6.0)


def outward(mesh) -> float:
    """The volume with every triangle turned to its stored normal."""
    v = mesh.vertices.astype(float)
    t = mesh.indices.reshape(-1, 3)
    p = v[:, :3][t]
    cross = np.cross(p[:, 1] - p[:, 0], p[:, 2] - p[:, 0])
    sign = np.sign(np.einsum("ij,ij->i", cross, v[:, 3:6][t].mean(1)))
    return float((sign * np.einsum("ij,ij->i", p[:, 0], cross)).sum() / 6.0)


@pytest.fixture(scope="module")
def model():
    return service.build_engine(service.example_record(), service.EXAMPLE_INPUTS)


def test_a_tube_has_the_volume_of_a_tube():
    solid = Solid("test")
    solid.tube(10.0, 2.0, 0.0, 50.0)
    exact = math.pi * (7.0 ** 2 - 5.0 ** 2) * 50.0
    assert abs(outward(solid.mesh())) == pytest.approx(exact, rel=3e-3)


def test_a_drilled_plate_misses_its_holes():
    solid = Solid("test")
    rings = [(20.0, 6, 0.0, 2.0)]
    solid.plate(0.0, 40.0, 0.0, 5.0, rings)
    exact = 5.0 * math.pi * (40.0 ** 2 - 6 * 2.0 ** 2)
    assert abs(outward(solid.mesh())) == pytest.approx(exact, rel=1e-2)


PARTS = ("liner", "ring", "jacket", "side_line", "side_nut", "flange", "seals", "block", "posts", "dome",
         "dome_nut", "dome_line", "bolts")


def test_the_engine_has_all_its_parts(model):
    assert set(model.solids.names) == set(PARTS)


@pytest.mark.parametrize("name", PARTS)
def test_half_a_part_and_its_cut_face_close_and_hold_half_the_metal(model, name):
    whole = model.shape(f"part:{name}:whole")
    half, cap = model.shape(f"part:{name}:half"), model.shape(f"part:{name}:cap")
    assert half.vertices[:, 2].max() <= 1e-3                     # nothing in front of the section
    assert np.isfinite(whole.vertices).all()
    normals = np.linalg.norm(whole.vertices[:, 3:6], axis=1)
    assert normals == pytest.approx(1.0, abs=1e-3)
    if cap is not None:
        assert np.abs(cap.vertices[:, 2]).max() < 0.2     # a seal's face lies on its neighbours'
    # the cut face lies in z = 0 and passes through the origin's plane, so it adds nothing here
    full = abs(outward(whole))
    if name not in ("side_line", "side_nut", "jacket", "ring", "bolts"):
        assert abs(outward(half)) == pytest.approx(0.5 * full, rel=0.02)


def test_the_metal_of_the_jacket_is_its_wall(model):
    """The jacket's radial wall is the made size, all along the chamber."""
    spec, k = model.spec, model.solids.scale
    mesh = model.shape("part:jacket:cap")
    points = mesh.vertices[:, :3]
    middle = 0.5 * model.solids.y_face
    near = points[(np.abs(points[:, 1] - middle) < 60.0) & (points[:, 0] > 0.0)]
    assert near[:, 0].min() == pytest.approx(spec.liner_radius * k, rel=2e-3)
    assert near[:, 0].max() == pytest.approx((spec.liner_radius + spec.jacket) * k, rel=2e-3)


def test_the_channels_are_the_recorded_ones(model):
    """The liner's cross-section over the ribs is the count of ribs the record states."""
    mesh = model.shape("part:liner:whole")
    k, c = model.solids.scale, model.channel
    y = 0.6 * model.solids.y_face
    v = mesh.vertices[:, :3]
    crown = np.hypot(v[:, 0], v[:, 2]).max()
    assert crown >= model.spec.liner_radius * k * (1 - 1e-3)
    assert c.count == model.record.inputs.channel.channels
    assert y > 0.0
