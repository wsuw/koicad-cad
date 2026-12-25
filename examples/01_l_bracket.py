"""Example 01: Parametric CNC Aluminum L-Bracket with Mounting Holes."""

import build123d as bd
import koicad_cad as kc

WIDTH = kc.param("width", 90.0, min=40.0, max=240.0, step=5.0, unit="mm", desc="Bracket width")
DEPTH = kc.param("depth", 55.0, min=30.0, max=120.0, step=5.0, unit="mm", desc="Base flange depth")
HEIGHT = kc.param("height", 70.0, min=35.0, max=160.0, step=5.0, unit="mm", desc="Vertical wall height")
THICK = kc.param("thickness", 6.0, min=3.0, max=16.0, step=1.0, unit="mm", desc="Wall thickness")
HOLE_DIA = kc.param("hole_dia", 6.6, min=3.4, max=14.0, step=0.2, unit="mm", desc="M6 clearance hole diameter")


@kc.model(name="l_bracket", domain="part")
def build() -> kc.Assembly:
    asm = kc.Assembly("l_bracket")
    w, d, h, t, hd = float(WIDTH), float(DEPTH), float(HEIGHT), float(THICK), float(HOLE_DIA)

    base = bd.Pos(0.0, 0.0, t * 0.5) * bd.Box(w, d, t)
    wall = bd.Pos(0.0, -d * 0.5 + t * 0.5, h * 0.5) * bd.Box(w, t, h)
    body = base.fuse(wall)

    # Twin base mounting holes + twin wall mounting holes
    hx = w * 0.30
    for sx in (-hx, hx):
        body = body - (bd.Pos(sx, d * 0.14, t * 0.5) * bd.Cylinder(hd * 0.5, t + 4.0))
        body = body - (
            bd.Pos(sx, -d * 0.5 + t * 0.5, h * 0.62)
            * bd.Rot(90.0, 0.0, 0.0)
            * bd.Cylinder(hd * 0.5, t + 4.0)
        )

    asm.add_part(body, name="bracket_body", material="brushed_aluminum")
    return asm
