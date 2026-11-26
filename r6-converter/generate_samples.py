#!/usr/bin/env python3
"""
Gera animações R6 de exemplo no formato oficial .rbxmx (KeyframeSequence do Roblox Studio)
e as converte para `animations/*.json` usando `convert_r6.py`.

Animações geradas:
- idle.rbxmx   -> animations/idle.json   (respiração sutil, loop)
- walk.rbxmx   -> animations/walk.json   (caminhada R6 clássica, loop)
- run.rbxmx    -> animations/run.json    (corrida inclinada, loop)
- attack.rbxmx -> animations/attack.json (golpe com braço direito, sem loop)
- wave.rbxmx   -> animations/wave.json   (aceno com braço direito, loop)
"""

from __future__ import annotations

import math
import subprocess
import sys
import xml.etree.ElementTree as ET
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parents[2]
SAMPLES_DIR = Path(__file__).resolve().parent / "samples"
ANIM_OUT_DIR = BASE_DIR / "animations"
CONVERTER = Path(__file__).resolve().parent / "convert_r6.py"


def cframe_from_euler_xyz(rx: float, ry: float, rz: float, px: float = 0.0, py: float = 0.0, pz: float = 0.0) -> tuple[float, ...]:
    cx, sx = math.cos(rx), math.sin(rx)
    cy, sy = math.cos(ry), math.sin(ry)
    cz, sz = math.cos(rz), math.sin(rz)
    # Rx * Ry * Rz
    r00 = cy * cz
    r01 = -cy * sz
    r02 = sy
    r10 = cx * sz + sx * sy * cz
    r11 = cx * cz - sx * sy * sz
    r12 = -sx * cy
    r20 = sx * sz - cx * sy * cz
    r21 = sx * cz + cx * sy * sz
    r22 = cx * cy
    return (px, py, pz, r00, r01, r02, r10, r11, r12, r20, r21, r22)


def add_prop_cframe(props: ET.Element, name: str, cf: tuple[float, ...]) -> None:
    el = ET.SubElement(props, "CoordinateFrame", name=name)
    tags = ("X", "Y", "Z", "R00", "R01", "R02", "R10", "R11", "R12", "R20", "R21", "R22")
    for tag, val in zip(tags, cf):
        sub = ET.SubElement(el, tag)
        sub.text = f"{val:.6f}"


def make_pose(parent: ET.Element, name: str, cf: tuple[float, ...], style: int = 0, direction: int = 2) -> ET.Element:
    item = ET.SubElement(parent, "Item", {"class": "Pose"})
    props = ET.SubElement(item, "Properties")
    ET.SubElement(props, "string", name="Name").text = name
    add_prop_cframe(props, "CFrame", cf)
    ET.SubElement(props, "token", name="EasingStyle").text = str(style)
    ET.SubElement(props, "token", name="EasingDirection").text = str(direction)
    ET.SubElement(props, "float", name="Weight").text = "1"
    return item


def build_rbxmx(name: str, loop: bool, frames: list[tuple[float, dict[str, tuple[float, ...]]]], out_path: Path) -> None:
    root = ET.Element("roblox", version="4")
    seq = ET.SubElement(root, "Item", {"class": "KeyframeSequence"})
    sprops = ET.SubElement(seq, "Properties")
    ET.SubElement(sprops, "string", name="Name").text = name
    ET.SubElement(sprops, "bool", name="Loop").text = "true" if loop else "false"
    ET.SubElement(sprops, "token", name="Priority").text = "2"

    for t, poses in frames:
        kf = ET.SubElement(seq, "Item", {"class": "Keyframe"})
        kprops = ET.SubElement(kf, "Properties")
        ET.SubElement(kprops, "string", name="Name").text = f"KF_{t:.2f}"
        ET.SubElement(kprops, "float", name="Time").text = f"{t:.4f}"

        hrp = make_pose(kf, "HumanoidRootPart", poses.get("HumanoidRootPart", cframe_from_euler_xyz(0, 0, 0)))
        torso = make_pose(hrp, "Torso", poses.get("Torso", cframe_from_euler_xyz(0, 0, 0)))
        for limb in ("Head", "Left Arm", "Right Arm", "Left Leg", "Right Leg"):
            make_pose(torso, limb, poses.get(limb, cframe_from_euler_xyz(0, 0, 0)))

    out_path.parent.mkdir(parents=True, exist_ok=True)
    tree = ET.ElementTree(root)
    ET.indent(tree, space="  ")
    tree.write(out_path, encoding="utf-8", xml_declaration=True)


def deg(d: float) -> float:
    return math.radians(d)


def main() -> int:
    SAMPLES_DIR.mkdir(parents=True, exist_ok=True)
    ANIM_OUT_DIR.mkdir(parents=True, exist_ok=True)

    # 1. IDLE (respiração leve, 2.0s)
    idle_frames = [
        (0.0, {
            "Torso": cframe_from_euler_xyz(0, 0, 0, 0, 0, 0),
            "Right Arm": cframe_from_euler_xyz(deg(-4), 0, deg(3)),
            "Left Arm": cframe_from_euler_xyz(deg(-4), 0, deg(-3)),
        }),
        (1.0, {
            "Torso": cframe_from_euler_xyz(0, 0, 0, 0, 0, 0.06),
            "Head": cframe_from_euler_xyz(deg(3), 0, 0),
            "Right Arm": cframe_from_euler_xyz(deg(-8), 0, deg(6)),
            "Left Arm": cframe_from_euler_xyz(deg(-8), 0, deg(-6)),
        }),
        (2.0, {
            "Torso": cframe_from_euler_xyz(0, 0, 0, 0, 0, 0),
            "Right Arm": cframe_from_euler_xyz(deg(-4), 0, deg(3)),
            "Left Arm": cframe_from_euler_xyz(deg(-4), 0, deg(-3)),
        }),
    ]

    # 2. WALK (ciclo clássico R6, 0.8s)
    walk_frames = [
        (0.0, {
            "Right Arm": cframe_from_euler_xyz(0, 0, deg(35)),
            "Left Arm": cframe_from_euler_xyz(0, 0, deg(35)),
            "Right Leg": cframe_from_euler_xyz(0, 0, deg(-35)),
            "Left Leg": cframe_from_euler_xyz(0, 0, deg(-35)),
        }),
        (0.2, {
            "Torso": cframe_from_euler_xyz(0, 0, 0, 0, 0, 0.12),
            "Right Arm": cframe_from_euler_xyz(0, 0, 0),
            "Left Arm": cframe_from_euler_xyz(0, 0, 0),
            "Right Leg": cframe_from_euler_xyz(0, 0, 0),
            "Left Leg": cframe_from_euler_xyz(0, 0, 0),
        }),
        (0.4, {
            "Right Arm": cframe_from_euler_xyz(0, 0, deg(-35)),
            "Left Arm": cframe_from_euler_xyz(0, 0, deg(-35)),
            "Right Leg": cframe_from_euler_xyz(0, 0, deg(35)),
            "Left Leg": cframe_from_euler_xyz(0, 0, deg(35)),
        }),
        (0.6, {
            "Torso": cframe_from_euler_xyz(0, 0, 0, 0, 0, 0.12),
            "Right Arm": cframe_from_euler_xyz(0, 0, 0),
            "Left Arm": cframe_from_euler_xyz(0, 0, 0),
            "Right Leg": cframe_from_euler_xyz(0, 0, 0),
            "Left Leg": cframe_from_euler_xyz(0, 0, 0),
        }),
        (0.8, {
            "Right Arm": cframe_from_euler_xyz(0, 0, deg(35)),
            "Left Arm": cframe_from_euler_xyz(0, 0, deg(35)),
            "Right Leg": cframe_from_euler_xyz(0, 0, deg(-35)),
            "Left Leg": cframe_from_euler_xyz(0, 0, deg(-35)),
        }),
    ]

    # 3. RUN (corrida mais rápida e inclinada, 0.55s)
    run_frames = [
        (0.0, {
            "Torso": cframe_from_euler_xyz(deg(12), 0, 0),
            "Head": cframe_from_euler_xyz(deg(-10), 0, 0),
            "Right Arm": cframe_from_euler_xyz(0, 0, deg(60)),
            "Left Arm": cframe_from_euler_xyz(0, 0, deg(60)),
            "Right Leg": cframe_from_euler_xyz(0, 0, deg(-55)),
            "Left Leg": cframe_from_euler_xyz(0, 0, deg(-55)),
        }),
        (0.14, {
            "Torso": cframe_from_euler_xyz(deg(12), 0, 0, 0, 0, 0.2),
            "Head": cframe_from_euler_xyz(deg(-10), 0, 0),
        }),
        (0.275, {
            "Torso": cframe_from_euler_xyz(deg(12), 0, 0),
            "Head": cframe_from_euler_xyz(deg(-10), 0, 0),
            "Right Arm": cframe_from_euler_xyz(0, 0, deg(-60)),
            "Left Arm": cframe_from_euler_xyz(0, 0, deg(-60)),
            "Right Leg": cframe_from_euler_xyz(0, 0, deg(55)),
            "Left Leg": cframe_from_euler_xyz(0, 0, deg(55)),
        }),
        (0.41, {
            "Torso": cframe_from_euler_xyz(deg(12), 0, 0, 0, 0, 0.2),
            "Head": cframe_from_euler_xyz(deg(-10), 0, 0),
        }),
        (0.55, {
            "Torso": cframe_from_euler_xyz(deg(12), 0, 0),
            "Head": cframe_from_euler_xyz(deg(-10), 0, 0),
            "Right Arm": cframe_from_euler_xyz(0, 0, deg(60)),
            "Left Arm": cframe_from_euler_xyz(0, 0, deg(60)),
            "Right Leg": cframe_from_euler_xyz(0, 0, deg(-55)),
            "Left Leg": cframe_from_euler_xyz(0, 0, deg(-55)),
        }),
    ]

    # 4. ATTACK (golpe de killer/arma com braço direito, 0.45s, sem loop)
    attack_frames = [
        (0.0, {}),
        (0.12, {
            "Torso": cframe_from_euler_xyz(0, 0, deg(-20)),
            "Right Arm": cframe_from_euler_xyz(deg(-20), 0, deg(145)),
            "Left Arm": cframe_from_euler_xyz(0, 0, deg(25)),
        }),
        (0.24, {
            "Torso": cframe_from_euler_xyz(deg(14), 0, deg(25)),
            "Right Arm": cframe_from_euler_xyz(deg(15), 0, deg(40)),
            "Left Arm": cframe_from_euler_xyz(0, 0, deg(-25)),
        }),
        (0.45, {}),
    ]

    # 5. WAVE (aceno com o braço direito, 1.0s, loop)
    wave_frames = [
        (0.0, {
            "Right Arm": cframe_from_euler_xyz(deg(-150), 0, deg(15)),
        }),
        (0.25, {
            "Right Arm": cframe_from_euler_xyz(deg(-170), 0, deg(35)),
            "Head": cframe_from_euler_xyz(0, deg(-8), 0),
        }),
        (0.50, {
            "Right Arm": cframe_from_euler_xyz(deg(-150), 0, deg(10)),
            "Head": cframe_from_euler_xyz(0, deg(8), 0),
        }),
        (0.75, {
            "Right Arm": cframe_from_euler_xyz(deg(-170), 0, deg(35)),
            "Head": cframe_from_euler_xyz(0, deg(-8), 0),
        }),
        (1.0, {
            "Right Arm": cframe_from_euler_xyz(deg(-150), 0, deg(15)),
        }),
    ]

    specs = [
        ("idle", True, idle_frames),
        ("walk", True, walk_frames),
        ("run", True, run_frames),
        ("attack", False, attack_frames),
        ("wave", True, wave_frames),
    ]

    for name, loop, frames in specs:
        rbxmx = SAMPLES_DIR / f"{name}.rbxmx"
        out_json = ANIM_OUT_DIR / f"{name}.json"
        build_rbxmx(name, loop, frames, rbxmx)
        subprocess.run(
            [sys.executable, str(CONVERTER), str(rbxmx), "-o", str(out_json)],
            check=True,
        )

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
