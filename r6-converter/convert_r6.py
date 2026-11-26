#!/usr/bin/env python3
"""
Conversor de animações Roblox R6 (.rbxmx ou .json único/lote do roblox_export_r6.lua)
para o formato JSON data-driven do Horizon R6 Animator (`animations/<nome>.json`).

Suporta:
  1. Um arquivo .rbxmx (KeyframeSequence XML) -> -o animations/nome.json
  2. Um arquivo .json único (`roblox_r6_keyframe_sequence_v1`) -> -o animations/nome.json
  3. Um arquivo .json em lote (`roblox_r6_batch_v1`, com vários IDs + nomes) -> --out-dir animations/
  4. Uma pasta inteira de .rbxmx / .json -> --out-dir animations/
"""

from __future__ import annotations

import argparse
import json
import math
import re
import sys
import xml.etree.ElementTree as ET
from pathlib import Path
from typing import Any

DEFAULT_STUD_TO_BLOCK = 0.3515625  # 6 * (0.9375 / 16): 2 studs = 12 px Minecraft (escala vanilla 0.9375)
MC_PIXEL = 0.9375 / 16.0             # 0.05859375 blocos por pixel de skin Minecraft

# Pivôs exatos do esqueleto vanilla Minecraft Java (em blocos, no espaço do Roblox: +X direita, +Y cima, -Z frente)
MC_SKELETON: dict[str, tuple[Vec3, Vec3]] = {
    "Head":      ((0.0,  6.0 * MC_PIXEL, 0.0), (0.0,  4.0 * MC_PIXEL, 0.0)),
    "Right Arm": ((4.0 * MC_PIXEL,  4.0 * MC_PIXEL, 0.0), ( 2.0 * MC_PIXEL, -4.0 * MC_PIXEL, 0.0)),
    "Left Arm":  ((-4.0 * MC_PIXEL, 4.0 * MC_PIXEL, 0.0), (-2.0 * MC_PIXEL, -4.0 * MC_PIXEL, 0.0)),
    "Right Leg": ((2.0 * MC_PIXEL, -6.0 * MC_PIXEL, 0.0), (0.0, -6.0 * MC_PIXEL, 0.0)),
    "Left Leg":  ((-2.0 * MC_PIXEL,-6.0 * MC_PIXEL, 0.0), (0.0, -6.0 * MC_PIXEL, 0.0)),
}

R6_OUTPUT_PARTS = [
    "Head",
    "Torso",
    "Left Arm",
    "Right Arm",
    "Left Leg",
    "Right Leg",
]

Mat3 = tuple[float, float, float, float, float, float, float, float, float]
Vec3 = tuple[float, float, float]
Quat = tuple[float, float, float, float]  # (x, y, z, w)


class CFrame:
    __slots__ = ("p", "m")

    def __init__(self, p: Vec3 = (0.0, 0.0, 0.0), m: Mat3 = (1, 0, 0, 0, 1, 0, 0, 0, 1)):
        self.p = p
        self.m = m

    @staticmethod
    def from_pos(x: float, y: float, z: float) -> "CFrame":
        return CFrame((x, y, z))

    @staticmethod
    def from_euler_xyz(rx: float, ry: float, rz: float) -> "CFrame":
        cx, sx = math.cos(rx), math.sin(rx)
        cy, sy = math.cos(ry), math.sin(ry)
        cz, sz = math.cos(rz), math.sin(rz)
        mx = (1.0, 0.0, 0.0, 0.0, cx, -sx, 0.0, sx, cx)
        my = (cy, 0.0, sy, 0.0, 1.0, 0.0, -sy, 0.0, cy)
        mz = (cz, -sz, 0.0, sz, cz, 0.0, 0.0, 0.0, 1.0)
        return CFrame((0.0, 0.0, 0.0), mat3_mul(mat3_mul(mx, my), mz))

    def __mul__(self, other: "CFrame") -> "CFrame":
        m = self.m
        op = other.p
        np = (
            m[0] * op[0] + m[1] * op[1] + m[2] * op[2] + self.p[0],
            m[3] * op[0] + m[4] * op[1] + m[5] * op[2] + self.p[1],
            m[6] * op[0] + m[7] * op[1] + m[8] * op[2] + self.p[2],
        )
        return CFrame(np, mat3_mul(m, other.m))

    def inverse(self) -> "CFrame":
        m = self.m
        mt = (m[0], m[3], m[6], m[1], m[4], m[7], m[2], m[5], m[8])
        px, py, pz = self.p
        np = (
            -(mt[0] * px + mt[1] * py + mt[2] * pz),
            -(mt[3] * px + mt[4] * py + mt[5] * pz),
            -(mt[6] * px + mt[7] * py + mt[8] * pz),
        )
        return CFrame(np, mt)

    def to_quat(self) -> Quat:
        return mat3_to_quat(self.m)


def mat3_mul(a: Mat3, b: Mat3) -> Mat3:
    return (
        a[0] * b[0] + a[1] * b[3] + a[2] * b[6],
        a[0] * b[1] + a[1] * b[4] + a[2] * b[7],
        a[0] * b[2] + a[1] * b[5] + a[2] * b[8],
        a[3] * b[0] + a[4] * b[3] + a[5] * b[6],
        a[3] * b[1] + a[4] * b[4] + a[5] * b[7],
        a[3] * b[2] + a[4] * b[5] + a[5] * b[8],
        a[6] * b[0] + a[7] * b[3] + a[8] * b[6],
        a[6] * b[1] + a[7] * b[4] + a[8] * b[7],
        a[6] * b[2] + a[7] * b[5] + a[8] * b[8],
    )


def mat3_to_quat(m: Mat3) -> Quat:
    m00, m01, m02, m10, m11, m12, m20, m21, m22 = m
    tr = m00 + m11 + m22
    if tr > 0.0:
        s = math.sqrt(tr + 1.0) * 2.0
        w = 0.25 * s
        x = (m21 - m12) / s
        y = (m02 - m20) / s
        z = (m10 - m01) / s
    elif m00 > m11 and m00 > m22:
        s = math.sqrt(1.0 + m00 - m11 - m22) * 2.0
        w = (m21 - m12) / s
        x = 0.25 * s
        y = (m01 + m10) / s
        z = (m02 + m20) / s
    elif m11 > m22:
        s = math.sqrt(1.0 + m11 - m00 - m22) * 2.0
        w = (m02 - m20) / s
        x = (m01 + m10) / s
        y = 0.25 * s
        z = (m12 + m21) / s
    else:
        s = math.sqrt(1.0 + m22 - m00 - m11) * 2.0
        w = (m10 - m01) / s
        x = (m02 + m20) / s
        y = (m12 + m21) / s
        z = 0.25 * s
    return quat_normalize((x, y, z, w))


def quat_to_mat3(q: Quat) -> Mat3:
    x, y, z, w = quat_normalize(q)
    xx, yy, zz = x * x, y * y, z * z
    xy, xz, yz = x * y, x * z, y * z
    wx, wy, wz = w * x, w * y, w * z
    return (
        1.0 - 2.0 * (yy + zz), 2.0 * (xy - wz), 2.0 * (xz + wy),
        2.0 * (xy + wz), 1.0 - 2.0 * (xx + zz), 2.0 * (yz - wx),
        2.0 * (xz - wy), 2.0 * (yz + wx), 1.0 - 2.0 * (xx + yy),
    )


def quat_normalize(q: Quat) -> Quat:
    x, y, z, w = q
    n = math.sqrt(x * x + y * y + z * z + w * w)
    if n < 1e-12:
        return (0.0, 0.0, 0.0, 1.0)
    return (x / n, y / n, z / n, w / n)


def quat_slerp(a: Quat, b: Quat, t: float) -> Quat:
    ax, ay, az, aw = quat_normalize(a)
    bx, by, bz, bw = quat_normalize(b)
    dot = ax * bx + ay * by + az * bz + aw * bw
    if dot < 0.0:
        bx, by, bz, bw = -bx, -by, -bz, -bw
        dot = -dot
    if dot > 0.9995:
        return quat_normalize((
            ax + t * (bx - ax),
            ay + t * (by - ay),
            az + t * (bz - az),
            aw + t * (bw - aw),
        ))
    theta_0 = math.acos(max(-1.0, min(1.0, dot)))
    theta = theta_0 * t
    sin_theta = math.sin(theta)
    sin_theta_0 = math.sin(theta_0)
    s0 = math.cos(theta) - dot * sin_theta / sin_theta_0
    s1 = sin_theta / sin_theta_0
    return quat_normalize((
        s0 * ax + s1 * bx,
        s0 * ay + s1 * by,
        s0 * az + s1 * bz,
        s0 * aw + s1 * bw,
    ))


def cframe_lerp(a: CFrame, b: CFrame, t: float) -> CFrame:
    p = (
        a.p[0] + t * (b.p[0] - a.p[0]),
        a.p[1] + t * (b.p[1] - a.p[1]),
        a.p[2] + t * (b.p[2] - a.p[2]),
    )
    q = quat_slerp(a.to_quat(), b.to_quat(), t)
    return CFrame(p, quat_to_mat3(q))


PI = math.pi
HALF_PI = math.pi * 0.5

R6_JOINTS: dict[str, tuple[CFrame, CFrame]] = {
    "Torso": (
        CFrame.from_euler_xyz(-HALF_PI, 0.0, PI),
        CFrame.from_euler_xyz(-HALF_PI, 0.0, PI),
    ),
    "Head": (
        CFrame.from_pos(0.0, 1.0, 0.0) * CFrame.from_euler_xyz(-HALF_PI, 0.0, PI),
        CFrame.from_pos(0.0, -0.5, 0.0) * CFrame.from_euler_xyz(-HALF_PI, 0.0, PI),
    ),
    "Right Arm": (
        CFrame.from_pos(1.0, 0.5, 0.0) * CFrame.from_euler_xyz(0.0, HALF_PI, 0.0),
        CFrame.from_pos(-0.5, 0.5, 0.0) * CFrame.from_euler_xyz(0.0, HALF_PI, 0.0),
    ),
    "Left Arm": (
        CFrame.from_pos(-1.0, 0.5, 0.0) * CFrame.from_euler_xyz(0.0, -HALF_PI, 0.0),
        CFrame.from_pos(0.5, 0.5, 0.0) * CFrame.from_euler_xyz(0.0, -HALF_PI, 0.0),
    ),
    "Right Leg": (
        CFrame.from_pos(1.0, -1.0, 0.0) * CFrame.from_euler_xyz(0.0, HALF_PI, 0.0),
        CFrame.from_pos(0.5, 1.0, 0.0) * CFrame.from_euler_xyz(0.0, HALF_PI, 0.0),
    ),
    "Left Leg": (
        CFrame.from_pos(-1.0, -1.0, 0.0) * CFrame.from_euler_xyz(0.0, -HALF_PI, 0.0),
        CFrame.from_pos(-0.5, 1.0, 0.0) * CFrame.from_euler_xyz(0.0, -HALF_PI, 0.0),
    ),
}

ROOT_HEIGHT_STUDS = 3.0


def sanitize_slug(name: str) -> str:
    slug = re.sub(r"[^a-zA-Z0-9_-]+", "_", name.strip()).strip("_").lower()
    return slug or "unnamed_anim"


def apply_roblox_easing(t: float, style: str, direction: str) -> float:
    t = max(0.0, min(1.0, t))
    style = (style or "Linear").lower()
    direction = (direction or "Out").lower()
    if style == "constant":
        return 0.0 if t < 1.0 else 1.0
    if style == "linear":
        return t

    def ease_in(x: float) -> float:
        if style == "quad":
            return x * x
        if style in ("cubic", "cubicv2"):
            return x * x * x
        if style == "quart":
            return x ** 4
        if style == "quint":
            return x ** 5
        if style == "sine":
            return 1.0 - math.cos((x * PI) / 2.0)
        if style == "expo":
            return 0.0 if x == 0.0 else math.pow(2.0, 10.0 * x - 10.0)
        if style == "circ":
            return 1.0 - math.sqrt(max(0.0, 1.0 - x * x))
        if style == "back":
            c1 = 1.70158
            c3 = c1 + 1.0
            return c3 * x * x * x - c1 * x * x
        if style == "elastic":
            if x == 0.0 or x == 1.0:
                return x
            c4 = (2.0 * PI) / 3.0
            return -math.pow(2.0, 10.0 * x - 10.0) * math.sin((x * 10.0 - 10.75) * c4)
        return x

    if direction == "in":
        return ease_in(t)
    if direction == "out":
        return 1.0 - ease_in(1.0 - t)
    if t < 0.5:
        return 0.5 * ease_in(2.0 * t)
    return 1.0 - 0.5 * ease_in(2.0 * (1.0 - t))


def parse_rbxmx(path: Path) -> list[dict[str, Any]]:
    tree = ET.parse(path)
    root = tree.getroot()

    seq_items = [item for item in root.iter("Item") if item.attrib.get("class") == "KeyframeSequence"]
    if not seq_items:
        raise ValueError(f"Nenhuma KeyframeSequence encontrada em {path}")

    def props_of(item: ET.Element) -> dict[str, ET.Element]:
        props = item.find("Properties")
        out: dict[str, ET.Element] = {}
        if props is not None:
            for ch in props:
                name = ch.attrib.get("name")
                if name:
                    out[name] = ch
        return out

    def text_prop(props: dict[str, ET.Element], key: str, default: str = "") -> str:
        el = props.get(key)
        return el.text.strip() if (el is not None and el.text) else default

    def float_prop(props: dict[str, ET.Element], key: str, default: float = 0.0) -> float:
        el = props.get(key)
        return float(el.text) if (el is not None and el.text) else default

    def bool_prop(props: dict[str, ET.Element], key: str, default: bool = False) -> bool:
        el = props.get(key)
        if el is not None and el.text:
            return el.text.strip().lower() == "true"
        return default

    def cframe_prop(props: dict[str, ET.Element], key: str) -> CFrame:
        el = props.get(key)
        if el is None:
            return CFrame()
        vals: dict[str, float] = {}
        for ch in el:
            if ch.text:
                vals[ch.tag] = float(ch.text)
        p = (vals.get("X", 0.0), vals.get("Y", 0.0), vals.get("Z", 0.0))
        m = (
            vals.get("R00", 1.0), vals.get("R01", 0.0), vals.get("R02", 0.0),
            vals.get("R10", 0.0), vals.get("R11", 1.0), vals.get("R12", 0.0),
            vals.get("R20", 0.0), vals.get("R21", 0.0), vals.get("R22", 1.0),
        )
        return CFrame(p, m)

    easing_styles = {
        "0": "Linear", "1": "Constant", "2": "Elastic",
        "3": "Cubic", "4": "Bounce", "5": "CubicV2",
    }
    easing_dirs = {"0": "In", "1": "Out", "2": "InOut"}

    parsed_list: list[dict[str, Any]] = []
    for idx, seq_item in enumerate(seq_items):
        seq_props = props_of(seq_item)
        fallback_name = path.stem if idx == 0 else f"{path.stem}_{idx}"
        seq_name = text_prop(seq_props, "Name", fallback_name)
        loop = bool_prop(seq_props, "Loop", True)

        keyframes: list[dict[str, Any]] = []
        for kf in seq_item.findall("Item"):
            if kf.attrib.get("class") != "Keyframe":
                continue
            kprops = props_of(kf)
            t = float_prop(kprops, "Time", 0.0)
            poses: dict[str, dict[str, Any]] = {}

            def walk_poses(parent: ET.Element) -> None:
                for ch in parent.findall("Item"):
                    if ch.attrib.get("class") == "Pose":
                        pprops = props_of(ch)
                        pname = text_prop(pprops, "Name", "")
                        if pname in (*R6_OUTPUT_PARTS, "HumanoidRootPart"):
                            cf = cframe_prop(pprops, "CFrame")
                            st_raw = text_prop(pprops, "EasingStyle", "0")
                            dr_raw = text_prop(pprops, "EasingDirection", "1")
                            poses[pname] = {
                                "cframe": cf,
                                "easing_style": easing_styles.get(st_raw, st_raw),
                                "easing_direction": easing_dirs.get(dr_raw, dr_raw),
                                "weight": float_prop(pprops, "Weight", 1.0),
                            }
                        walk_poses(ch)

            walk_poses(kf)
            keyframes.append({"time": t, "poses": poses})

        keyframes.sort(key=lambda k: k["time"])
        parsed_list.append({"name": seq_name, "asset_id": "", "loop": loop, "keyframes": keyframes})
    return parsed_list


def _parse_single_lua_entry(raw: dict[str, Any], fallback_name: str) -> dict[str, Any]:
    kfs: list[dict[str, Any]] = []
    for kf in raw.get("keyframes", []):
        poses: dict[str, dict[str, Any]] = {}
        for pname, pdata in kf.get("poses", {}).items():
            cf_raw = pdata.get("cframe", {})
            pos = tuple(float(v) for v in cf_raw.get("pos", [0.0, 0.0, 0.0]))
            mat = tuple(float(v) for v in cf_raw.get("mat", [1, 0, 0, 0, 1, 0, 0, 0, 1]))
            poses[pname] = {
                "cframe": CFrame(pos, mat),  # type: ignore[arg-type]
                "easing_style": pdata.get("easing_style", "Linear"),
                "easing_direction": pdata.get("easing_direction", "Out"),
                "weight": float(pdata.get("weight", 1.0)),
            }
        kfs.append({"time": float(kf.get("time", 0.0)), "poses": poses})
    kfs.sort(key=lambda k: k["time"])
    return {
        "name": raw.get("name", fallback_name),
        "asset_id": str(raw.get("asset_id", "")),
        "loop": bool(raw.get("loop", True)),
        "keyframes": kfs,
    }


def parse_lua_json(path: Path) -> list[dict[str, Any]]:
    text = path.read_text(encoding="utf-8")
    # Suporta colar direto o Output do Roblox Studio (com === BEGIN R6 BATCH JSON === ... === END R6 BATCH JSON === e timestamps)
    if "=== BEGIN R6 BATCH JSON ===" in text and "=== END R6 BATCH JSON ===" in text:
        body = text.split("=== BEGIN R6 BATCH JSON ===", 1)[1].split("=== END R6 BATCH JSON ===", 1)[0]
        cleaned_lines: list[str] = []
        for line in body.splitlines():
            # Remove prefixo de timestamp do Output do Studio (ex: "  05:20:01.123  ")
            line = re.sub(r"^\s*\d{2}:\d{2}:\d{2}\.\d{3}\s+", "", line)
            cleaned_lines.append(line.strip())
        text = "".join(cleaned_lines)
    raw = json.loads(text)
    if isinstance(raw, dict) and "animations" in raw and isinstance(raw["animations"], list):
        return [
            _parse_single_lua_entry(entry, f"{path.stem}_{i}")
            for i, entry in enumerate(raw["animations"])
        ]
    if isinstance(raw, list):
        return [
            _parse_single_lua_entry(entry, f"{path.stem}_{i}")
            for i, entry in enumerate(raw)
        ]
    return [_parse_single_lua_entry(raw, path.stem)]


def r6_cframe_to_mc(cf_studs: CFrame, stud_to_block: float) -> tuple[list[float], list[float]]:
    tx = -cf_studs.p[0] * stud_to_block
    ty = cf_studs.p[1] * stud_to_block
    tz = -cf_studs.p[2] * stud_to_block
    qx, qy, qz, qw = cf_studs.to_quat()
    return (
        [round(tx, 5), round(ty, 5), round(tz, 5)],
        [round(-qx, 6), round(qy, 6), round(-qz, 6), round(qw, 6)],
    )


def sample_part_track(keyframes: list[dict[str, Any]], part_name: str, time_sec: float) -> CFrame:
    pts: list[tuple[float, CFrame, str, str]] = []
    for kf in keyframes:
        if part_name in kf["poses"]:
            p = kf["poses"][part_name]
            pts.append((kf["time"], p["cframe"], p["easing_style"], p["easing_direction"]))
    if not pts:
        return CFrame()
    if time_sec <= pts[0][0]:
        return pts[0][1]
    if time_sec >= pts[-1][0]:
        return pts[-1][1]
    for i in range(len(pts) - 1):
        t0, c0, style, direction = pts[i]
        t1, c1, _, _ = pts[i + 1]
        if t0 <= time_sec <= t1:
            span = t1 - t0
            if span <= 1e-6:
                return c1
            alpha = apply_roblox_easing((time_sec - t0) / span, style, direction)
            return cframe_lerp(c0, c1, alpha)
    return pts[-1][1]


def compute_fk_at_time(
    keyframes: list[dict[str, Any]],
    time_sec: float,
    rig: str = "minecraft",
    stud_to_block: float = DEFAULT_STUD_TO_BLOCK,
) -> dict[str, CFrame]:
    def scale_cf(cf: CFrame, s: float) -> CFrame:
        return CFrame((cf.p[0] * s, cf.p[1] * s, cf.p[2] * s), cf.m)

    if rig == "r6":
        root_cf = CFrame.from_pos(0.0, ROOT_HEIGHT_STUDS, 0.0) * sample_part_track(
            keyframes, "HumanoidRootPart", time_sec
        )
        torso_c0, torso_c1 = R6_JOINTS["Torso"]
        torso_pose = sample_part_track(keyframes, "Torso", time_sec)
        torso_cf = root_cf * torso_c0 * torso_pose * torso_c1.inverse()

        result: dict[str, CFrame] = {"Torso": scale_cf(torso_cf, stud_to_block)}
        for part in ("Head", "Left Arm", "Right Arm", "Left Leg", "Right Leg"):
            c0, c1 = R6_JOINTS[part]
            pose = sample_part_track(keyframes, part, time_sec)
            result[part] = scale_cf(torso_cf * c0 * pose * c1.inverse(), stud_to_block)
        return result

    # Rig "minecraft": aplica as rotações/deslocamentos das juntas R6 sobre o esqueleto exato do Minecraft (em blocos!)
    hrp_pose = scale_cf(sample_part_track(keyframes, "HumanoidRootPart", time_sec), stud_to_block)
    root_cf = CFrame.from_pos(0.0, 18.0 * MC_PIXEL, 0.0) * hrp_pose

    torso_c0, torso_c1 = R6_JOINTS["Torso"]
    torso_pose = scale_cf(sample_part_track(keyframes, "Torso", time_sec), stud_to_block)
    torso_delta = CFrame((0.0, 0.0, 0.0), torso_c0.m) * torso_pose * CFrame((0.0, 0.0, 0.0), torso_c1.m).inverse()
    torso_cf = root_cf * torso_delta

    result = {"Torso": torso_cf}
    for part in ("Head", "Left Arm", "Right Arm", "Left Leg", "Right Leg"):
        c0, c1 = R6_JOINTS[part]
        pose = scale_cf(sample_part_track(keyframes, part, time_sec), stud_to_block)
        joint_motion = CFrame((0.0, 0.0, 0.0), c0.m) * pose * CFrame((0.0, 0.0, 0.0), c1.m).inverse()
        pivot, from_pivot = MC_SKELETON[part]
        result[part] = torso_cf * CFrame.from_pos(*pivot) * joint_motion * CFrame.from_pos(*from_pivot)
    return result


def _leg_sole_y(frame: dict[str, Any], leg: str) -> float:
    p = frame["parts"][leg]
    qx, qy, qz, qw = p["rotation"]
    # Rotaciona (0, -6 * MC_PIXEL, 0) pelo quaternion para achar a altura exata da sola do pé
    hy = -6.0 * MC_PIXEL
    tx = 2.0 * (-qz * hy)
    ty = 0.0
    tz = 2.0 * (qx * hy)
    dy = hy + qw * ty + qz * tx - qx * tz
    return float(p["translation"][1]) + dy


def detect_footstep_ticks(out_frames: list[dict[str, Any]], loop: bool) -> list[int]:
    """
    Detecta automaticamente os ticks de contato de cada pé com o chão
    usando a altura real da sola (e garantindo espaçamento mínimo de meio ciclo).
    """
    if not loop or len(out_frames) < 4:
        return []
    n = len(out_frames) - 1 if len(out_frames) > 2 else len(out_frames)
    min_gap = max(3, n // 3)
    candidates: list[tuple[float, int]] = []
    for leg in ("Left Leg", "Right Leg"):
        ys = [_leg_sole_y(out_frames[i], leg) for i in range(n)]
        ymin, ymax = min(ys), max(ys)
        amp = ymax - ymin
        if amp < 0.025:
            continue
        peak_idx = max(range(n), key=lambda i: ys[i])
        best_idx: int | None = None
        for step in range(1, n):
            i = (peak_idx + step) % n
            prev_y = ys[(i - 1) % n]
            next_y = ys[(i + 1) % n]
            if ys[i] <= prev_y and ys[i] <= next_y and (ymax - ys[i]) >= amp * 0.55:
                best_idx = i
                break
        if best_idx is None:
            best_idx = min(range(n), key=lambda i: ys[i])
        candidates.append((amp, int(out_frames[best_idx]["tick"])))

    # Prioriza a perna com maior movimento vertical para ancorar o ciclo corretamente em strafes
    candidates.sort(key=lambda item: item[0], reverse=True)
    dedup: list[int] = []
    for _, t in candidates:
        if not dedup or min(abs(t - dedup[0]), n - abs(t - dedup[0])) >= min_gap:
            dedup.append(t)
    if len(dedup) == 1 and n >= 8:
        half = (dedup[0] + n // 2) % n
        dedup.append(half)
    dedup.sort()
    return dedup


def convert_animation(
    parsed: dict[str, Any],
    stud_to_block: float = DEFAULT_STUD_TO_BLOCK,
    step_ticks: int = 1,
    loop_override: bool | None = None,
    name_override: str | None = None,
    rig: str = "minecraft",
) -> dict[str, Any]:
    keyframes = parsed["keyframes"]
    if not keyframes:
        raise ValueError(f"A animação '{parsed.get('name')}' não possui keyframes")

    duration_sec = max(0.05, max(kf["time"] for kf in keyframes))
    total_ticks = max(1, int(round(duration_sec * 20.0)))
    step_ticks = max(1, step_ticks)
    loop = parsed["loop"] if loop_override is None else loop_override
    anim_name = name_override if name_override else parsed["name"]

    out_frames: list[dict[str, Any]] = []
    tick = 0
    while tick <= total_ticks:
        t_sec = min(duration_sec, tick / 20.0)
        fk = compute_fk_at_time(keyframes, t_sec, rig=rig, stud_to_block=stud_to_block)
        parts_out: dict[str, Any] = {}
        for part in R6_OUTPUT_PARTS:
            # fk já está em blocos quando rig == "minecraft" ou rig == "r6"
            trans, rot = r6_cframe_to_mc(fk[part], 1.0)
            parts_out[part] = {
                "translation": trans,
                "rotation": rot,
                "scale": [1.0, 1.0, 1.0],
            }
        out_frames.append({
            "tick": tick,
            "interpolation_duration": step_ticks,
            "parts": parts_out,
        })
        if tick == total_ticks:
            break
        tick = min(total_ticks, tick + step_ticks)

    footsteps = detect_footstep_ticks(out_frames, loop)
    out_obj: dict[str, Any] = {
        "format": "horizon_r6_anim_v1",
        "name": anim_name,
        "loop": loop,
        "duration_ticks": total_ticks,
        "stud_to_block": stud_to_block,
        "footstep_ticks": footsteps,
        "keyframes": out_frames,
    }
    if parsed.get("asset_id"):
        out_obj["roblox_asset_id"] = parsed["asset_id"]
    return out_obj


def load_entries(path: Path) -> list[dict[str, Any]]:
    if path.is_dir():
        entries: list[dict[str, Any]] = []
        for child in sorted(path.iterdir()):
            if child.suffix.lower() in (".rbxmx", ".json"):
                entries.extend(load_entries(child))
        return entries
    suffix = path.suffix.lower()
    if suffix == ".rbxmx":
        return parse_rbxmx(path)
    if suffix == ".json":
        return parse_lua_json(path)
    raise ValueError(f"Formato não suportado: {path} (use .rbxmx, .json ou pasta)")


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Converte animações Roblox R6 (.rbxmx / .json único ou lote) para Horizon JSON"
    )
    parser.add_argument("input", type=Path, help="Arquivo .rbxmx, .json (único ou lote) ou pasta")
    parser.add_argument("-o", "--output", type=Path, default=None, help="Arquivo JSON de saída (para entrada única)")
    parser.add_argument("--out-dir", type=Path, default=None, help="Pasta de saída (para lote ou múltiplos arquivos)")
    parser.add_argument("--name", type=str, default=None, help="Sobrescrever nome da animação (entrada única)")
    parser.add_argument("--scale", type=float, default=DEFAULT_STUD_TO_BLOCK, help="Escala studs -> blocos (padrão: 0.3515625)")
    parser.add_argument("--rig", choices=["minecraft", "r6"], default="minecraft", help="Proporções dos pivôs (minecraft vanilla ou r6 puro)")
    parser.add_argument("--step-ticks", type=int, default=1, help="Intervalo de amostragem em ticks (padrão: 1)")
    parser.add_argument("--loop", choices=["true", "false"], default=None, help="Sobrescrever flag de loop")
    args = parser.parse_args()

    if args.output is None and args.out_dir is None:
        args.out_dir = Path("animations")

    entries = load_entries(args.input)
    if not entries:
        print("Nenhuma animação encontrada na entrada.", file=sys.stderr)
        return 1

    loop_ovr = None if args.loop is None else (args.loop == "true")

    if args.output is not None and len(entries) == 1:
        converted = convert_animation(
            entries[0],
            stud_to_block=args.scale,
            step_ticks=args.step_ticks,
            loop_override=loop_ovr,
            name_override=args.name,
            rig=args.rig,
        )
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(json.dumps(converted, indent=2), encoding="utf-8")
        rid = f" [ID {converted['roblox_asset_id']}]" if converted.get("roblox_asset_id") else ""
        print(f"Convertido '{converted['name']}'{rid} -> {args.output} ({len(converted['keyframes'])} frames, {converted['duration_ticks']} ticks)")
        return 0

    out_dir = args.out_dir or args.output.parent  # type: ignore[union-attr]
    out_dir.mkdir(parents=True, exist_ok=True)

    used_names: dict[str, int] = {}
    for entry in entries:
        converted = convert_animation(
            entry,
            stud_to_block=args.scale,
            step_ticks=args.step_ticks,
            loop_override=loop_ovr,
            rig=args.rig,
        )
        slug = sanitize_slug(converted["name"])
        idx = used_names.get(slug, 0)
        used_names[slug] = idx + 1
        if idx > 0:
            slug = f"{slug}_{idx}"
        out_path = out_dir / f"{slug}.json"
        out_path.write_text(json.dumps(converted, indent=2), encoding="utf-8")
        rid = f" [ID {converted['roblox_asset_id']}]" if converted.get("roblox_asset_id") else ""
        print(f"Convertido '{converted['name']}'{rid} -> {out_path} ({len(converted['keyframes'])} frames, {converted['duration_ticks']} ticks)")

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
