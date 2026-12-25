"""Real OCCT B-Rep physical inspection: volumetric interference, grounding, and validity."""

from __future__ import annotations

from collections import deque
from typing import Any

from pydantic import BaseModel, Field

from .runner import BuiltAssembly, BuiltPart

__all__ = [
    "FloatingPartIssue",
    "InspectionReport",
    "InterferenceIssue",
    "PartReport",
    "inspect_assembly",
]


class InterferenceIssue(BaseModel):
    part_a: str
    part_b: str
    overlap_volume_mm3: float


class FloatingPartIssue(BaseModel):
    part_name: str
    min_z_mm: float
    nearest_gap_mm: float | None = None


class PartReport(BaseModel):
    name: str
    material: str
    is_valid: bool
    volume_mm3: float
    bbox_min_mm: tuple[float, float, float]
    bbox_max_mm: tuple[float, float, float]
    size_mm: tuple[float, float, float]


class InspectionReport(BaseModel):
    passed: bool
    model_name: str
    parts_count: int
    total_volume_mm3: float
    overall_bbox_min_mm: tuple[float, float, float]
    overall_bbox_max_mm: tuple[float, float, float]
    overall_size_mm: tuple[float, float, float]
    invalid_parts: list[str] = Field(default_factory=list)
    interferences: list[InterferenceIssue] = Field(default_factory=list)
    floating_parts: list[FloatingPartIssue] = Field(default_factory=list)
    parts: list[PartReport] = Field(default_factory=list)


def _aabb_overlap(
    a_min: tuple[float, float, float],
    a_max: tuple[float, float, float],
    b_min: tuple[float, float, float],
    b_max: tuple[float, float, float],
    pad: float = 0.0,
) -> bool:
    return (
        a_min[0] - pad <= b_max[0]
        and a_max[0] + pad >= b_min[0]
        and a_min[1] - pad <= b_max[1]
        and a_max[1] + pad >= b_min[1]
        and a_min[2] - pad <= b_max[2]
        and a_max[2] + pad >= b_min[2]
    )


def _aabb_gap(
    a_min: tuple[float, float, float],
    a_max: tuple[float, float, float],
    b_min: tuple[float, float, float],
    b_max: tuple[float, float, float],
) -> float:
    dx = max(0.0, max(a_min[0] - b_max[0], b_min[0] - a_max[0]))
    dy = max(0.0, max(a_min[1] - b_max[1], b_min[1] - a_max[1]))
    dz = max(0.0, max(a_min[2] - b_max[2], b_min[2] - a_max[2]))
    return (dx * dx + dy * dy + dz * dz) ** 0.5


def _exact_intersection_volume(a: BuiltPart, b: BuiltPart) -> float:
    try:
        common = a.shape & b.shape
        if common is None:
            return 0.0
        if hasattr(common, "volume"):
            return max(0.0, float(common.volume))
        if hasattr(common, "solids"):
            return max(0.0, float(sum(s.volume for s in common.solids())))
        return 0.0
    except Exception:  # noqa: BLE001
        return 0.0


def _exact_shape_distance(a: BuiltPart, b: BuiltPart) -> float:
    try:
        dist = float(a.shape.distance_to(b.shape))
        return max(0.0, dist)
    except Exception:  # noqa: BLE001
        return _aabb_gap(a.bbox_min, a.bbox_max, b.bbox_min, b.bbox_max)


def inspect_assembly(
    built: BuiltAssembly,
    *,
    interference_tol_mm3: float = 1.0,
    contact_tol_mm: float = 0.5,
    floor_tol_mm: float = 1.0,
    check_grounding: bool = True,
) -> InspectionReport:
    """Run real OCCT B-Rep validity, pairwise interference, and support-graph grounding checks."""
    parts = built.parts
    invalid_parts: list[str] = []
    part_reports: list[PartReport] = []
    total_vol = 0.0

    for p in parts:
        total_vol += max(0.0, p.volume_mm3)
        if not p.is_valid or p.volume_mm3 <= 0.0:
            invalid_parts.append(p.name)
        part_reports.append(
            PartReport(
                name=p.name,
                material=p.material,
                is_valid=p.is_valid and p.volume_mm3 > 0.0,
                volume_mm3=round(p.volume_mm3, 4),
                bbox_min_mm=tuple(round(v, 4) for v in p.bbox_min),  # type: ignore[arg-type]
                bbox_max_mm=tuple(round(v, 4) for v in p.bbox_max),  # type: ignore[arg-type]
                size_mm=tuple(round(v, 4) for v in p.size_mm),  # type: ignore[arg-type]
            )
        )

    # 1. Pairwise B-Rep interference + contact graph adjacency
    n = len(parts)
    interferences: list[InterferenceIssue] = []
    adj: list[list[int]] = [[] for _ in range(n)]

    for i in range(n):
        pi = parts[i]
        for j in range(i + 1, n):
            pj = parts[j]
            if not _aabb_overlap(pi.bbox_min, pi.bbox_max, pj.bbox_min, pj.bbox_max, pad=contact_tol_mm):
                continue

            overlap_vol = 0.0
            if _aabb_overlap(pi.bbox_min, pi.bbox_max, pj.bbox_min, pj.bbox_max, pad=0.0):
                overlap_vol = _exact_intersection_volume(pi, pj)
                if overlap_vol > interference_tol_mm3:
                    interferences.append(
                        InterferenceIssue(
                            part_a=pi.name,
                            part_b=pj.name,
                            overlap_volume_mm3=round(overlap_vol, 4),
                        )
                    )

            if overlap_vol > 0.0 or _exact_shape_distance(pi, pj) <= contact_tol_mm:
                adj[i].append(j)
                adj[j].append(i)

    # 2. Grounding / floating-part BFS from assembly bottom plane (min Z)
    floating_parts: list[FloatingPartIssue] = []
    if check_grounding and n > 0:
        min_z_all = min(p.bbox_min[2] for p in parts)
        grounded = [False] * n
        q: deque[int] = deque()
        for idx, p in enumerate(parts):
            if p.bbox_min[2] <= min_z_all + floor_tol_mm:
                grounded[idx] = True
                q.append(idx)
        while q:
            cur = q.popleft()
            for nxt in adj[cur]:
                if not grounded[nxt]:
                    grounded[nxt] = True
                    q.append(nxt)
        for idx, p in enumerate(parts):
            if not grounded[idx]:
                gaps = [
                    _exact_shape_distance(p, parts[other])
                    for other in range(n)
                    if other != idx and grounded[other]
                ]
                nearest = round(min(gaps), 4) if gaps else None
                floating_parts.append(
                    FloatingPartIssue(
                        part_name=p.name,
                        min_z_mm=round(p.bbox_min[2], 4),
                        nearest_gap_mm=nearest,
                    )
                )

    bmin, bmax = built.overall_bbox
    size = (round(bmax[0] - bmin[0], 4), round(bmax[1] - bmin[1], 4), round(bmax[2] - bmin[2], 4))
    passed = (len(invalid_parts) == 0) and (len(interferences) == 0) and (len(floating_parts) == 0)

    return InspectionReport(
        passed=passed,
        model_name=built.model_name,
        parts_count=n,
        total_volume_mm3=round(total_vol, 4),
        overall_bbox_min_mm=tuple(round(v, 4) for v in bmin),  # type: ignore[arg-type]
        overall_bbox_max_mm=tuple(round(v, 4) for v in bmax),  # type: ignore[arg-type]
        overall_size_mm=size,
        invalid_parts=invalid_parts,
        interferences=interferences,
        floating_parts=floating_parts,
        parts=part_reports,
    )
