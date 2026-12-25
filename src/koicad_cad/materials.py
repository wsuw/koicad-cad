"""Scalar PBR material lookup and world-space box UV projection."""

from __future__ import annotations

import logging
import math

import numpy as np
import trimesh
from pydantic import BaseModel
from trimesh.visual import TextureVisuals
from trimesh.visual.material import PBRMaterial

logger = logging.getLogger(__name__)

__all__ = [
    "MATERIAL_TABLE",
    "PBRMaterialSpec",
    "apply_world_box_uv",
    "get_pbr_material",
]


class PBRMaterialSpec(BaseModel):
    """Scalar metallic-roughness PBR material specification."""

    name: str
    rgba: tuple[float, float, float, float]
    metallic: float
    roughness: float

    def to_trimesh_material(self) -> PBRMaterial:
        kwargs: dict[str, object] = {
            "name": self.name,
            "baseColorFactor": list(self.rgba),
            "metallicFactor": float(self.metallic),
            "roughnessFactor": float(self.roughness),
        }
        if self.rgba[3] < 1.0:
            kwargs["alphaMode"] = "BLEND"
        return PBRMaterial(**kwargs)


# (rgba, metallic, roughness)
MATERIAL_TABLE: dict[str, tuple[tuple[float, float, float, float], float, float]] = {
    "oak_wood": ((0.68, 0.50, 0.31, 1.0), 0.0, 0.72),
    "walnut_wood": ((0.36, 0.23, 0.14, 1.0), 0.0, 0.65),
    "brushed_aluminum": ((0.78, 0.80, 0.82, 1.0), 0.88, 0.32),
    "matte_steel": ((0.46, 0.48, 0.51, 1.0), 0.80, 0.48),
    "abs_plastic": ((0.22, 0.23, 0.25, 1.0), 0.0, 0.45),
    "linen_beige": ((0.84, 0.80, 0.72, 1.0), 0.0, 0.90),
    "velvet_gray": ((0.42, 0.43, 0.46, 1.0), 0.0, 0.88),
    "concrete": ((0.64, 0.63, 0.61, 1.0), 0.0, 0.92),
    "glass": ((0.82, 0.90, 0.94, 0.32), 0.0, 0.06),
    "plaster_white": ((0.93, 0.92, 0.90, 1.0), 0.0, 0.86),
    "ceramic_gloss": ((0.94, 0.935, 0.92, 1.0), 0.0, 0.12),
    "chrome_polished": ((0.88, 0.90, 0.92, 1.0), 0.96, 0.08),
    "mirror": ((0.92, 0.94, 0.96, 1.0), 1.0, 0.02),
    "porcelain_tile": ((0.68, 0.66, 0.63, 1.0), 0.0, 0.32),
    "brass_brushed": ((0.80, 0.67, 0.42, 1.0), 0.90, 0.24),
    "dark_metal": ((0.18, 0.19, 0.21, 1.0), 0.85, 0.28),
}

_DEFAULT_MATERIAL_NAME = "matte_steel"


def _parse_hex_color(
    hex_color: str,
    default_alpha: float = 1.0,
) -> tuple[float, float, float, float]:
    raw = hex_color.strip().lstrip("#")
    if len(raw) == 3:
        raw = "".join(ch * 2 for ch in raw)
    if len(raw) == 6:
        r = int(raw[0:2], 16) / 255.0
        g = int(raw[2:4], 16) / 255.0
        b = int(raw[4:6], 16) / 255.0
        return (r, g, b, default_alpha)
    if len(raw) == 8:
        r = int(raw[0:2], 16) / 255.0
        g = int(raw[2:4], 16) / 255.0
        b = int(raw[4:6], 16) / 255.0
        a = int(raw[6:8], 16) / 255.0
        return (r, g, b, a)
    raise ValueError(f"Invalid hex color {hex_color!r}: expected #RGB, #RRGGBB, or #RRGGBBAA")


def get_pbr_material(name: str, hex_color: str | None = None) -> PBRMaterialSpec:
    """Look up a scalar PBR material by name, with optional hex color override."""
    key = (name or "").strip().lower()
    if key in MATERIAL_TABLE:
        rgba, metallic, roughness = MATERIAL_TABLE[key]
        resolved_name = key
    else:
        rgba, metallic, roughness = MATERIAL_TABLE[_DEFAULT_MATERIAL_NAME]
        resolved_name = key or _DEFAULT_MATERIAL_NAME

    if hex_color:
        try:
            rgba = _parse_hex_color(hex_color, default_alpha=rgba[3])
        except (ValueError, TypeError, AttributeError):
            logger.warning(
                "Invalid hex color %r for material %r; falling back to preset default RGBA",
                hex_color,
                resolved_name,
            )

    return PBRMaterialSpec(
        name=resolved_name,
        rgba=rgba,
        metallic=metallic,
        roughness=roughness,
    )


def _box_uv_for_axis(pos: np.ndarray, axis: int, inv_tile: float) -> np.ndarray:
    """Project 3D point(s) onto world-space box UV for dominant normal axis (0=X, 1=Y, 2=Z)."""
    if axis == 0:
        return np.stack((pos[..., 1] * inv_tile, pos[..., 2] * inv_tile), axis=-1).astype(np.float32)
    if axis == 1:
        return np.stack((pos[..., 0] * inv_tile, pos[..., 2] * inv_tile), axis=-1).astype(np.float32)
    return np.stack((pos[..., 0] * inv_tile, pos[..., 1] * inv_tile), axis=-1).astype(np.float32)


def _crease_aware_corner_normals(
    vertices: np.ndarray,
    faces: np.ndarray,
    face_normals: np.ndarray,
    src_vertex_normals: np.ndarray,
    crease_angle_deg: float | None = 35.0,
) -> tuple[np.ndarray, np.ndarray]:
    """Compute per-corner normals (F*3, 3) and boolean crease-vertex mask (V,)."""
    num_v = len(vertices)
    num_f = len(faces)
    crease_mask = np.zeros(num_v, dtype=bool)
    if num_f == 0:
        return np.zeros((0, 3), dtype=np.float64), crease_mask

    fn_len = np.linalg.norm(face_normals, axis=-1, keepdims=True)
    fn_unit = np.where(fn_len > 1e-12, face_normals / np.maximum(fn_len, 1e-12), 0.0)

    if src_vertex_normals.shape != (num_v, 3):
        return np.repeat(fn_unit, 3, axis=0), np.ones(num_v, dtype=bool)

    if crease_angle_deg is None or float(crease_angle_deg) >= 180.0:
        return src_vertex_normals[faces].reshape(-1, 3), crease_mask

    angle_deg = max(0.0, float(crease_angle_deg))
    cos_thresh = math.cos(math.radians(angle_deg))
    half_cos_thresh = math.cos(0.5 * math.radians(angle_deg))

    flat_v = faces.ravel()
    flat_f = np.repeat(np.arange(num_f, dtype=np.int64), 3)

    corner_dots = np.sum(fn_unit[flat_f] * src_vertex_normals[flat_v], axis=-1)
    min_dot = np.ones(num_v, dtype=np.float64)
    np.minimum.at(min_dot, flat_v, corner_dots)

    crease_mask = min_dot < half_cos_thresh - 1e-7
    crease_vs = np.flatnonzero(crease_mask)
    out_normals = src_vertex_normals[flat_v].copy()
    if crease_vs.size == 0:
        return out_normals, crease_mask

    # Compute corner angles only when crease vertices exist
    v0 = vertices[faces[:, 0]]
    v1 = vertices[faces[:, 1]]
    v2 = vertices[faces[:, 2]]
    e01 = v1 - v0
    e12 = v2 - v1
    e20 = v0 - v2
    l01 = np.maximum(np.linalg.norm(e01, axis=-1), 1e-12)
    l12 = np.maximum(np.linalg.norm(e12, axis=-1), 1e-12)
    l20 = np.maximum(np.linalg.norm(e20, axis=-1), 1e-12)
    a0 = np.arccos(np.clip(np.sum(e01 * (-e20), axis=-1) / (l01 * l20), -1.0, 1.0))
    a1 = np.arccos(np.clip(np.sum(e12 * (-e01), axis=-1) / (l12 * l01), -1.0, 1.0))
    a2 = np.arccos(np.clip(np.sum(e20 * (-e12), axis=-1) / (l20 * l12), -1.0, 1.0))
    flat_a = np.stack((a0, a1, a2), axis=1).ravel()

    order = np.argsort(flat_v, kind="mergesort")
    sorted_v = flat_v[order]
    counts = np.bincount(sorted_v, minlength=num_v)
    starts = np.empty(num_v, dtype=np.int64)
    starts[0] = 0
    if num_v > 1:
        np.cumsum(counts[:-1], out=starts[1:])

    for vid in crease_vs:
        s = int(starts[vid])
        c = int(counts[vid])
        if c <= 1:
            if c == 1:
                c_idx = int(order[s])
                out_normals[c_idx] = fn_unit[flat_f[c_idx]]
            continue
        c_idxs = order[s : s + c]
        f_ids = flat_f[c_idxs]
        f_nrms = fn_unit[f_ids]
        c_ang = flat_a[c_idxs]
        dots = f_nrms @ f_nrms.T
        visited = [False] * c
        for start_i in range(c):
            if visited[start_i]:
                continue
            comp: list[int] = [start_i]
            visited[start_i] = True
            head = 0
            while head < len(comp):
                cur = comp[head]
                head += 1
                for nxt in range(c):
                    if not visited[nxt] and dots[cur, nxt] >= cos_thresh:
                        visited[nxt] = True
                        comp.append(nxt)
            gn = np.sum(f_nrms[comp] * c_ang[comp, None], axis=0)
            glen = float(np.linalg.norm(gn))
            gn_unit = gn / glen if glen > 1e-12 else f_nrms[comp[0]]
            for local_i in comp:
                out_normals[c_idxs[local_i]] = gn_unit

    return out_normals, crease_mask


def apply_world_box_uv(
    mesh: trimesh.Trimesh,
    tile_size_mm: float = 500.0,
    crease_angle_deg: float | None = 35.0,
) -> trimesh.Trimesh:
    """Assign world-space box-projected UVs with indexed seam-only vertex splitting.

    Preserves shared vertices across smooth same-projection interiors (keeping GLB
    size compact and meshes welded for Blender modifiers), splitting vertices ONLY
    along UV projection-axis seams or sharp creases above *crease_angle_deg*.
    """
    if tile_size_mm <= 0:
        raise ValueError(f"tile_size_mm must be positive, got {tile_size_mm}")

    existing_material = getattr(mesh.visual, "material", None)
    if len(mesh.faces) == 0 or len(mesh.vertices) == 0:
        out = mesh.copy()
        out.visual = TextureVisuals(
            uv=np.zeros((len(out.vertices), 2), dtype=np.float32),
            material=existing_material,
        )
        return out

    vertices = np.asarray(mesh.vertices, dtype=np.float64)
    faces = np.asarray(mesh.faces, dtype=np.int64)
    num_v = len(vertices)
    num_f = len(faces)
    face_normals = np.asarray(mesh.face_normals, dtype=np.float64)
    src_vertex_normals = np.asarray(mesh.vertex_normals, dtype=np.float64)

    corner_normals, crease_mask = _crease_aware_corner_normals(
        vertices,
        faces,
        face_normals,
        src_vertex_normals,
        crease_angle_deg=crease_angle_deg,
    )

    abs_n = np.abs(face_normals)
    dominant_axis = np.argmax(abs_n, axis=1)  # (F,) in {0, 1, 2}

    flat_v = faces.ravel()
    flat_f = np.repeat(np.arange(num_f, dtype=np.int64), 3)
    flat_ax = dominant_axis[flat_f]

    min_ax = np.full(num_v, 3, dtype=np.int64)
    max_ax = np.full(num_v, -1, dtype=np.int64)
    np.minimum.at(min_ax, flat_v, flat_ax)
    np.maximum.at(max_ax, flat_v, flat_ax)

    uv_seam_mask = max_ax > min_ax
    needs_split = uv_seam_mask | crease_mask
    split_vs = np.flatnonzero(needs_split)

    inv_tile = 1.0 / float(tile_size_mm)

    # Base arrays for original vertices 0..num_v-1
    base_ax = np.where(min_ax <= 2, min_ax, 2)
    out_uv = np.empty((num_v, 2), dtype=np.float32)
    for ax in (0, 1, 2):
        mask = base_ax == ax
        if np.any(mask):
            out_uv[mask] = _box_uv_for_axis(vertices[mask], ax, inv_tile)

    if src_vertex_normals.shape == (num_v, 3):
        out_normals = src_vertex_normals.copy()
    else:
        out_normals = np.zeros((num_v, 3), dtype=np.float64)
        out_normals[:, 2] = 1.0

    out_faces_flat = flat_v.copy()
    extra_verts: list[np.ndarray] = []
    extra_uvs: list[np.ndarray] = []
    extra_normals: list[np.ndarray] = []

    if split_vs.size > 0:
        order = np.argsort(flat_v, kind="mergesort")
        sorted_v = flat_v[order]
        counts = np.bincount(sorted_v, minlength=num_v)
        starts = np.empty(num_v, dtype=np.int64)
        starts[0] = 0
        if num_v > 1:
            np.cumsum(counts[:-1], out=starts[1:])

        next_vid = num_v
        for vid in split_vs:
            s = int(starts[vid])
            c = int(counts[vid])
            if c == 0:
                continue
            v_pos = vertices[vid]
            c_idxs = order[s : s + c]
            c_axes = flat_ax[c_idxs]
            c_nrms = corner_normals[c_idxs]

            # Group corners sharing BOTH projection axis and corner normal
            groups: list[tuple[int, np.ndarray, list[int]]] = []
            for local_i in range(c):
                ax_i = int(c_axes[local_i])
                nrm_i = c_nrms[local_i]
                placed = False
                for g_ax, g_nrm, g_members in groups:
                    if g_ax == ax_i and float(np.dot(g_nrm, nrm_i)) >= 0.9999:
                        g_members.append(int(c_idxs[local_i]))
                        placed = True
                        break
                if not placed:
                    groups.append((ax_i, nrm_i, [int(c_idxs[local_i])]))

            for g_idx, (g_ax, g_nrm, g_members) in enumerate(groups):
                g_uv = _box_uv_for_axis(v_pos, g_ax, inv_tile)
                if g_idx == 0:
                    out_uv[vid] = g_uv
                    out_normals[vid] = g_nrm
                else:
                    new_vid = next_vid
                    next_vid += 1
                    extra_verts.append(v_pos)
                    extra_uvs.append(g_uv)
                    extra_normals.append(g_nrm)
                    for c_idx in g_members:
                        out_faces_flat[c_idx] = new_vid

    if extra_verts:
        final_verts = np.vstack([vertices, np.asarray(extra_verts, dtype=np.float64)])
        final_uv = np.vstack([out_uv, np.asarray(extra_uvs, dtype=np.float32)])
        final_normals = np.vstack([out_normals, np.asarray(extra_normals, dtype=np.float64)])
    else:
        final_verts = vertices
        final_uv = out_uv
        final_normals = out_normals

    final_faces = out_faces_flat.reshape((num_f, 3))
    out = trimesh.Trimesh(
        vertices=final_verts,
        faces=final_faces,
        vertex_normals=final_normals,
        process=False,
    )
    out.visual = TextureVisuals(uv=final_uv, material=existing_material)
    return out
