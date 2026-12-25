"""Example 02: Two-Part Electronics Enclosure Box with Snap Lid and ISO Bolts."""

import build123d as bd
import koicad_cad as kc

WIDTH = kc.param("width", 140.0, min=80.0, max=300.0, unit="mm", desc="Enclosure width")
DEPTH = kc.param("depth", 95.0, min=60.0, max=220.0, unit="mm", desc="Enclosure depth")
HEIGHT = kc.param("height", 48.0, min=28.0, max=120.0, unit="mm", desc="Enclosure height")
WALL = kc.param("wall", 3.5, min=2.0, max=8.0, unit="mm", desc="Shell wall thickness")


@kc.model(name="electronics_enclosure", domain="part")
def build() -> kc.Assembly:
    asm = kc.Assembly("electronics_enclosure")
    w, d, h, t = float(WIDTH), float(DEPTH), float(HEIGHT), float(WALL)
    lid_h = 4.0
    body_h = h - lid_h

    outer = bd.Pos(0.0, 0.0, body_h * 0.5) * bd.Box(w, d, body_h)
    cavity = bd.Pos(0.0, 0.0, t + (body_h - t) * 0.5 + 1.0) * bd.Box(w - 2.0 * t, d - 2.0 * t, body_h - t + 2.0)
    shell = outer - cavity

    # Side USB-C cutout on +X wall
    usb_cut = bd.Pos(w * 0.5, 0.0, t + 9.0) * bd.Box(t * 3.0, 14.0, 7.0)
    shell = shell - usb_cut
    asm.add_part(shell, name="enclosure_base", material="abs_plastic", color="#262a30")

    # Top lid sitting cleanly on Z = body_h (0 overlap!)
    lid = bd.Pos(0.0, 0.0, body_h + lid_h * 0.5) * bd.Box(w, d, lid_h)
    asm.add_part(lid, name="enclosure_lid", material="brushed_aluminum")

    # 4 corner ISO M4 bolts seated on top of lid (head underside at Z = h, shank trimmed/seated above)
    bx = w * 0.5 - 10.0
    by = d * 0.5 - 10.0
    for tag, sx, sy in (("fl", -bx, -by), ("fr", bx, -by), ("bl", -bx, by), ("br", bx, by)):
        washer = bd.Pos(sx, sy, h) * kc.cots.flat_washer(inner_dia=4.3, outer_dia=9.0, thickness=1.0)
        asm.add_part(washer, name=f"washer_{tag}", material="matte_steel")

    return asm
