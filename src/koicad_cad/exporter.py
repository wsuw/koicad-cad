"""Multi-format industrial CAD exporter (STEP, PBR GLB, STL, 2D DXF, BOM JSON/CSV)."""

from __future__ import annotations

from collections.abc import Mapping, Sequence
import csv
import json
from pathlib import Path
from typing import Any

import build123d as bd
import ezdxf
import numpy as np
import trimesh

from .inspector import InspectionReport, inspect_assembly
from .materials import apply_world_box_uv, get_pbr_material
from .runner import BuiltAssembly, BuiltPart, execute_script

__all__ = [
    "build_script",
    "export_assembly",
    "export_bom",
    "export_dxf",
    "export_glb",
    "export_step",
    "export_stl",
]

# CAD (mm, +Z up) -> glTF 2.0 (m, +Y up, right-handed)
_CAD_TO_GLTF = np.array(
    [
        [0.001, 0.0, 0.0, 0.0],
        [0.0, 0.0, 0.001, 0.0],
        [0.0, -0.001, 0.0, 0.0],
        [0.0, 0.0, 0.0, 1.0],
    ],
    dtype=np.float64,
)


def _tessellate_part(
    part: BuiltPart,
    *,
    tolerance: float = 0.08,
    angular_tolerance: float = 0.2,
) -> trimesh.Trimesh:
    verts_raw, tris_raw = part.shape.tessellate(tolerance, angular_tolerance)
    if not verts_raw or not tris_raw:
        return trimesh.Trimesh(vertices=np.zeros((0, 3)), faces=np.zeros((0, 3), dtype=np.int64))
    verts = np.asarray([(v.X, v.Y, v.Z) for v in verts_raw], dtype=np.float64)
    faces = np.asarray(tris_raw, dtype=np.int64)
    mesh = trimesh.Trimesh(vertices=verts, faces=faces, process=True)
    return mesh


def export_step(built: BuiltAssembly, path: str | Path) -> Path:
    """Export all rigid B-Rep parts as a single industrial AP214/AP203 STEP assembly."""
    out = Path(path)
    out.parent.mkdir(parents=True, exist_ok=True)
    shapes = [p.shape for p in built.parts]
    if not shapes:
        raise ValueError("Cannot export STEP: assembly has no parts")
    compound = bd.Compound(children=shapes) if len(shapes) > 1 else shapes[0]
    bd.export_step(compound, str(out))
    return out


def export_glb(
    built: BuiltAssembly,
    path: str | Path,
    *,
    tolerance: float = 0.08,
    angular_tolerance: float = 0.2,
    crease_angle_deg: float | None = 35.0,
) -> Path:
    """Export all parts as a PBR glTF 2.0 binary (.glb) in meters, +Y up."""
    out = Path(path)
    out.parent.mkdir(parents=True, exist_ok=True)
    scene = trimesh.Scene()
    for part in built.parts:
        mesh = _tessellate_part(part, tolerance=tolerance, angular_tolerance=angular_tolerance)
        if len(mesh.faces) == 0:
            continue
        mat = get_pbr_material(part.material, hex_color=part.color).to_trimesh_material()
        mesh = apply_world_box_uv(mesh, crease_angle_deg=crease_angle_deg)
        mesh.visual.material = mat
        mesh.apply_transform(_CAD_TO_GLTF)
        scene.add_geometry(mesh, node_name=part.name, geom_name=part.name)
    out.write_bytes(scene.export(file_type="glb"))
    return out


def export_stl(
    built: BuiltAssembly,
    path: str | Path,
    *,
    tolerance: float = 0.05,
    angular_tolerance: float = 0.15,
) -> Path:
    """Export merged binary STL in CAD millimeters (+Z up), ready for 3D printing."""
    out = Path(path)
    out.parent.mkdir(parents=True, exist_ok=True)
    meshes = [
        _tessellate_part(p, tolerance=tolerance, angular_tolerance=angular_tolerance)
        for p in built.parts
    ]
    meshes = [m for m in meshes if len(m.faces) > 0]
    if not meshes:
        raise ValueError("Cannot export STL: assembly produced no triangles")
    merged = meshes[0] if len(meshes) == 1 else trimesh.util.concatenate(meshes)
    out.write_bytes(merged.export(file_type="stl"))
    return out


def export_dxf(built: BuiltAssembly, path: str | Path) -> Path:
    """Export declared 2D profiles (or top-down XY part projections if none declared) to DXF."""
    out = Path(path)
    out.parent.mkdir(parents=True, exist_ok=True)
    doc = ezdxf.new("R2010")
    msp = doc.modelspace()

    if built.profiles_2d:
        for prof in built.profiles_2d:
            layer = prof.name
            if layer not in doc.layers:
                doc.layers.add(layer)
            edges = prof.sketch.edges() if hasattr(prof.sketch, "edges") else []
            for edge in edges:
                pts = [edge.position_at(t / 24.0) for t in range(25)]
                coords = [(float(p.X), float(p.Y)) for p in pts]
                if len(coords) >= 2:
                    msp.add_lwpolyline(coords, dxfattribs={"layer": layer})
    else:
        for part in built.parts:
            layer = part.name
            if layer not in doc.layers:
                doc.layers.add(layer)
            x0, y0, _ = part.bbox_min
            x1, y1, _ = part.bbox_max
            msp.add_lwpolyline(
                [(x0, y0), (x1, y0), (x1, y1), (x0, y1), (x0, y0)],
                dxfattribs={"layer": layer},
            )

    doc.saveas(str(out))
    return out


def export_bom(built: BuiltAssembly, out_dir: str | Path) -> tuple[Path, Path]:
    """Export Bill of Materials as both ``bom.json`` and ``bom.csv``."""
    base = Path(out_dir)
    base.mkdir(parents=True, exist_ok=True)
    rows = [
        {
            "name": p.name,
            "material": p.material,
            "color": p.color or "",
            "size_x_mm": round(p.size_mm[0], 3),
            "size_y_mm": round(p.size_mm[1], 3),
            "size_z_mm": round(p.size_mm[2], 3),
            "volume_mm3": round(p.volume_mm3, 3),
            "is_valid": p.is_valid,
        }
        for p in built.parts
    ]
    bom_json = base / "bom.json"
    bom_json.write_text(
        json.dumps(
            {
                "model_name": built.model_name,
                "domain": built.domain,
                "params": built.params_used,
                "parts": rows,
            },
            indent=2,
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )
    bom_csv = base / "bom.csv"
    with bom_csv.open("w", encoding="utf-8", newline="") as fh:
        writer = csv.DictWriter(
            fh,
            fieldnames=["name", "material", "color", "size_x_mm", "size_y_mm", "size_z_mm", "volume_mm3", "is_valid"],
        )
        writer.writeheader()
        writer.writerows(rows)
    return bom_json, bom_csv


def export_assembly(
    built: BuiltAssembly,
    out_dir: str | Path,
    *,
    formats: Sequence[str] = ("step", "glb", "bom"),
) -> dict[str, str]:
    """Export selected formats into ``out_dir`` and return ``{format: file_path}``."""
    base = Path(out_dir)
    base.mkdir(parents=True, exist_ok=True)
    outputs: dict[str, str] = {}
    fmt_set = {f.strip().lower() for f in formats}

    if "step" in fmt_set:
        outputs["step"] = str(export_step(built, base / "model.step"))
    if "glb" in fmt_set:
        outputs["glb"] = str(export_glb(built, base / "model.glb"))
    if "stl" in fmt_set:
        outputs["stl"] = str(export_stl(built, base / "model.stl"))
    if "dxf" in fmt_set:
        outputs["dxf"] = str(export_dxf(built, base / "profiles.dxf"))
    if "bom" in fmt_set:
        bj, bc = export_bom(built, base)
        outputs["bom_json"] = str(bj)
        outputs["bom_csv"] = str(bc)
    return outputs


def build_script(
    source: str,
    *,
    out_dir: str | Path | None = None,
    params: Mapping[str, float | int] | None = None,
    formats: Sequence[str] = ("step", "glb", "bom"),
    inspect: bool = True,
    render: bool = False,
) -> dict[str, Any]:
    """One-call Text-to-CAD pipeline: validate -> build -> inspect -> export (+ optional render)."""
    built = execute_script(source, params=params)
    report: InspectionReport | None = inspect_assembly(built) if inspect else None
    files: dict[str, str] = {}

    if out_dir is not None:
        files = export_assembly(built, out_dir, formats=formats)
        if render:
            from .renderer import render_4up

            files["views_4up"] = str(render_4up(built, Path(out_dir) / "views_4up.png"))

    return {
        "ok": True if report is None else report.passed,
        "model_name": built.model_name,
        "domain": built.domain,
        "build_ms": round(built.build_ms, 2),
        "params": built.params_used,
        "files": files,
        "inspection": report.model_dump() if report is not None else None,
    }
