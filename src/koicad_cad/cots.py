"""Parametric COTS (commercial off-the-shelf) hardware parts built with build123d."""

from __future__ import annotations

import math

import build123d as bd

__all__ = ["cabinet_handle", "flat_washer", "furniture_leg", "iso_bolt", "iso_nut"]


def _as_solid(shape: bd.Shape) -> bd.Solid:
    """Return a single valid ``bd.Solid`` from a build123d boolean result."""
    if isinstance(shape, bd.Solid):
        return shape
    solids = shape.solids()
    if len(solids) != 1:
        raise ValueError(f"Expected a single solid, got {len(solids)}")
    return solids[0]


def furniture_leg(
    height: float = 150.0,
    top_dia: float = 45.0,
    bottom_dia: float = 28.0,
) -> bd.Solid:
    """Tapered furniture leg with a top mounting flange; Z=0 at the base."""
    if height <= 0 or top_dia <= 0 or bottom_dia <= 0:
        raise ValueError("height, top_dia, and bottom_dia must be positive")

    flange_h = min(8.0, height * 0.15)
    shaft_h = height - flange_h
    overlap = min(0.5, flange_h * 0.25)

    shaft = bd.Cone(
        bottom_radius=bottom_dia / 2.0,
        top_radius=top_dia / 2.0,
        height=shaft_h + overlap,
        align=(bd.Align.CENTER, bd.Align.CENTER, bd.Align.MIN),
    )
    flange = bd.Cylinder(
        radius=top_dia * 0.7,
        height=flange_h,
        align=(bd.Align.CENTER, bd.Align.CENTER, bd.Align.MIN),
    ).moved(bd.Location((0.0, 0.0, shaft_h)))

    return _as_solid(shaft.fuse(flange))


def cabinet_handle(
    length: float = 160.0,
    standoff: float = 28.0,
    bar_dia: float = 12.0,
) -> bd.Solid:
    """Bar-style cabinet pull with two mounting posts; Z=0 at mounting face."""
    if length <= bar_dia or standoff <= bar_dia or bar_dia <= 0:
        raise ValueError("Require bar_dia > 0, length > bar_dia, and standoff > bar_dia")

    r = bar_dia / 2.0
    post_x = (length - bar_dia) / 2.0
    bar_z = standoff - r

    left_post = bd.Cylinder(
        radius=r,
        height=bar_z,
        align=(bd.Align.CENTER, bd.Align.CENTER, bd.Align.MIN),
    ).moved(bd.Location((-post_x, 0.0, 0.0)))

    right_post = bd.Cylinder(
        radius=r,
        height=bar_z,
        align=(bd.Align.CENTER, bd.Align.CENTER, bd.Align.MIN),
    ).moved(bd.Location((post_x, 0.0, 0.0)))

    bar = (
        bd.Cylinder(
            radius=r,
            height=length - bar_dia,
            align=(bd.Align.CENTER, bd.Align.CENTER, bd.Align.CENTER),
        )
        .rotate(bd.Axis.Y, 90.0)
        .moved(bd.Location((0.0, 0.0, bar_z)))
    )

    left_cap = bd.Sphere(radius=r).moved(bd.Location((-post_x, 0.0, bar_z)))
    right_cap = bd.Sphere(radius=r).moved(bd.Location((post_x, 0.0, bar_z)))

    return _as_solid(left_post.fuse(right_post, bar, left_cap, right_cap))


def iso_bolt(diameter: float = 6.0, length: float = 25.0) -> bd.Solid:
    """ISO hex-head bolt with cylindrical shank; Z=0 at underside of head."""
    if diameter <= 0 or length <= 0:
        raise ValueError("diameter and length must be positive")

    across_flats = diameter * 1.65
    hex_radius = across_flats / math.sqrt(3.0)
    head_height = diameter * 0.65
    overlap = min(0.2, head_height * 0.25)

    hex_face = bd.RegularPolygon(radius=hex_radius, side_count=6)
    head = bd.extrude(hex_face, amount=head_height)

    shank = bd.Cylinder(
        radius=diameter / 2.0,
        height=length + overlap,
        align=(bd.Align.CENTER, bd.Align.CENTER, bd.Align.MAX),
    ).moved(bd.Location((0.0, 0.0, overlap)))

    return _as_solid(head.fuse(shank))


def iso_nut(diameter: float = 6.0, thickness: float | None = None) -> bd.Solid:
    """ISO hex nut with through bore; Z=0 at bottom face."""
    if diameter <= 0:
        raise ValueError("diameter must be positive")
    h = float(thickness) if thickness is not None else diameter * 0.8
    if h <= 0:
        raise ValueError("thickness must be positive")

    across_flats = diameter * 1.65
    hex_radius = across_flats / math.sqrt(3.0)
    hex_face = bd.RegularPolygon(radius=hex_radius, side_count=6)
    body = bd.extrude(hex_face, amount=h)
    bore = bd.Cylinder(
        radius=diameter / 2.0,
        height=h + 2.0,
        align=(bd.Align.CENTER, bd.Align.CENTER, bd.Align.MIN),
    ).moved(bd.Location((0.0, 0.0, -1.0)))
    return _as_solid(body - bore)


def flat_washer(
    inner_dia: float = 6.4,
    outer_dia: float = 12.0,
    thickness: float = 1.6,
) -> bd.Solid:
    """ISO flat washer resting on Z=0."""
    if inner_dia <= 0 or outer_dia <= inner_dia or thickness <= 0:
        raise ValueError("Require 0 < inner_dia < outer_dia and thickness > 0")
    outer = bd.Cylinder(
        radius=outer_dia / 2.0,
        height=thickness,
        align=(bd.Align.CENTER, bd.Align.CENTER, bd.Align.MIN),
    )
    hole = bd.Cylinder(
        radius=inner_dia / 2.0,
        height=thickness + 2.0,
        align=(bd.Align.CENTER, bd.Align.CENTER, bd.Align.MIN),
    ).moved(bd.Location((0.0, 0.0, -1.0)))
    return _as_solid(outer - hole)
