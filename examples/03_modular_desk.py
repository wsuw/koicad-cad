"""Example 03: Nordic Parametric Study Desk with Tapered Legs and Apron Frame."""

import build123d as bd
import koicad_cad as kc

WIDTH = kc.param("width", 1200.0, min=800.0, max=2000.0, step=20.0, unit="mm", desc="Desk width")
DEPTH = kc.param("depth", 620.0, min=450.0, max=900.0, step=20.0, unit="mm", desc="Desk depth")
HEIGHT = kc.param("height", 740.0, min=680.0, max=820.0, step=10.0, unit="mm", desc="Desk height")
TOP_THICK = kc.param("top_thickness", 28.0, min=18.0, max=45.0, step=2.0, unit="mm", desc="Tabletop thickness")


@kc.model(name="nordic_study_desk", domain="furniture")
def build() -> kc.Assembly:
    asm = kc.Assembly("nordic_study_desk")
    w, d, h, tt = float(WIDTH), float(DEPTH), float(HEIGHT), float(TOP_THICK)
    leg_h = h - tt

    top = bd.Pos(0.0, 0.0, leg_h + tt * 0.5) * bd.Box(w, d, tt)
    asm.add_part(top, name="desk_top", material="oak_wood")

    lx = w * 0.5 - 65.0
    ly = d * 0.5 - 65.0
    leg_solid = kc.cots.furniture_leg(height=leg_h, top_dia=48.0, bottom_dia=30.0)
    for tag, px, py in (("fl", -lx, -ly), ("fr", lx, -ly), ("bl", -lx, ly), ("br", lx, ly)):
        asm.add_part(bd.Pos(px, py, 0.0) * leg_solid, name=f"leg_{tag}", material="walnut_wood")

    return asm
