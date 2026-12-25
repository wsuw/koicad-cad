"""Optional headless 4-view orthographic inspection renderer (requires ``koicad-cad[render]``)."""

from __future__ import annotations

from pathlib import Path

import numpy as np

from .exporter import _tessellate_part
from .materials import get_pbr_material
from .runner import BuiltAssembly

__all__ = ["render_4up"]


def render_4up(built: BuiltAssembly, path: str | Path, *, dpi: int = 130) -> Path:
    """Render a 2x2 inspection sheet (ISO, Front, Side, Top) via Matplotlib."""
    try:
        import matplotlib

        matplotlib.use("Agg")
        import matplotlib.pyplot as plt
        from mpl_toolkits.mplot3d.art3d import Poly3DCollection
    except ImportError as exc:
        raise RuntimeError(
            'Optional dependency "render" is required. Install with: pip install "koicad-cad[render]"'
        ) from exc

    out = Path(path)
    out.parent.mkdir(parents=True, exist_ok=True)

    part_meshes = []
    for p in built.parts:
        mesh = _tessellate_part(p, tolerance=0.25, angular_tolerance=0.35)
        if len(mesh.faces) == 0:
            continue
        mat = get_pbr_material(p.material, hex_color=p.color)
        part_meshes.append((mesh, mat.rgba))

    bmin, bmax = built.overall_bbox
    cx = 0.5 * (bmin[0] + bmax[0])
    cy = 0.5 * (bmin[1] + bmax[1])
    cz = 0.5 * (bmin[2] + bmax[2])
    half = max(bmax[0] - bmin[0], bmax[1] - bmin[1], bmax[2] - bmin[2], 10.0) * 0.6

    views = [
        ("Isometric", 28, -52),
        ("Front (-Y)", 0, -90),
        ("Right (+X)", 0, 0),
        ("Top (+Z)", 90, -90),
    ]

    fig = plt.figure(figsize=(10, 8), dpi=dpi)
    for idx, (title, elev, azim) in enumerate(views, start=1):
        ax = fig.add_subplot(2, 2, idx, projection="3d")
        for mesh, rgba in part_meshes:
            tris = mesh.vertices[mesh.faces]
            if len(tris) > 2500:
                step = max(1, len(tris) // 2500)
                tris = tris[::step]
            poly = Poly3DCollection(tris, facecolors=[rgba], edgecolors=(0.15, 0.15, 0.18, 0.2), linewidths=0.25)
            ax.add_collection3d(poly)
        ax.set_xlim(cx - half, cx + half)
        ax.set_ylim(cy - half, cy + half)
        ax.set_zlim(cz - half, cz + half)
        ax.set_box_aspect((1, 1, 1))
        ax.view_init(elev=elev, azim=azim)
        ax.set_title(title, fontsize=10)
        ax.set_xlabel("X (mm)", fontsize=7)
        ax.set_ylabel("Y (mm)", fontsize=7)
        ax.set_zlabel("Z (mm)", fontsize=7)
        ax.tick_params(labelsize=6)

    fig.suptitle(f"{built.model_name} ({len(built.parts)} parts)", fontsize=12)
    fig.subplots_adjust(left=0.04, right=0.96, bottom=0.05, top=0.92, wspace=0.12, hspace=0.16)
    fig.savefig(str(out), dpi=dpi)
    plt.close(fig)
    return out
