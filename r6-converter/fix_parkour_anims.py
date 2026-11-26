"""Pos-processa animacoes convertidas do Roblox R6 para corrigir flutuacao (HipHeight),
normalizar Vault/Kong e gerar animacoes atleticas de Pulo e Air Dive no formato horizon_r6_anim_v1.
"""
import json
import math
import pathlib

ANIM_DIR = pathlib.Path(r"C:\Users\namee\dimensional\mod\src\main\resources\assets\dimensional_r6\animations")
MC_PIXEL = 0.9375 / 16.0
HALF_LEG = 6.0 * MC_PIXEL
HALF_TORSO = 6.0 * MC_PIXEL


def qrot(q, v):
    x, y, z, w = q
    vx, vy, vz = v
    tx = 2.0 * (y * vz - z * vy)
    ty = 2.0 * (z * vx - x * vz)
    tz = 2.0 * (x * vy - y * vx)
    return (
        vx + w * tx + (y * tz - z * ty),
        vy + w * ty + (z * tx - x * tz),
        vz + w * tz + (x * ty - y * tx),
    )


def quat_mul(a, b):
    ax, ay, az, aw = a
    bx, by, bz, bw = b
    return [
        round(aw * bx + ax * bw + ay * bz - az * by, 6),
        round(aw * by - ax * bz + ay * bw + az * bx, 6),
        round(aw * bz + ax * by - ay * bx + az * bw, 6),
        round(aw * bw - ax * bx - ay * by - az * bz, 6),
    ]


def quat_from_euler_xyz(rx_deg, ry_deg, rz_deg):
    rx, ry, rz = math.radians(rx_deg) * 0.5, math.radians(ry_deg) * 0.5, math.radians(rz_deg) * 0.5
    qx = (math.sin(rx), 0.0, 0.0, math.cos(rx))
    qy = (0.0, math.sin(ry), 0.0, math.cos(ry))
    qz = (0.0, 0.0, math.sin(rz), math.cos(rz))
    return quat_mul(qz, quat_mul(qy, qx))


def min_body_y(parts, include_torso=False):
    ys = []
    for leg in ("Left Leg", "Right Leg"):
        xf = parts.get(leg)
        if not xf:
            continue
        t = xf["translation"]
        q = xf["rotation"]
        n = math.sqrt(sum(c * c for c in q)) or 1.0
        q = [c / n for c in q]
        # Account for 4x12x4 box extents along rotated axes
        for sx in (-2 * MC_PIXEL, 2 * MC_PIXEL):
            for sy in (-HALF_LEG, HALF_LEG):
                for sz in (-2 * MC_PIXEL, 2 * MC_PIXEL):
                    ys.append(t[1] + qrot(q, (sx, sy, sz))[1])
    if include_torso and "Torso" in parts:
        xf = parts["Torso"]
        t = xf["translation"]
        q = xf["rotation"]
        n = math.sqrt(sum(c * c for c in q)) or 1.0
        q = [c / n for c in q]
        for sy in (-HALF_TORSO, HALF_TORSO):
            for sz in (-2 * MC_PIXEL, 2 * MC_PIXEL):
                ys.append(t[1] + qrot(q, (0.0, sy, sz))[1])
    return min(ys) if ys else 0.0


def shift_parts_y(parts, dy):
    for pdata in parts.values():
        pdata["translation"][1] = round(pdata["translation"][1] + dy, 5)


def ground_animation(filename, include_torso=False, margin=0.0):
    path = ANIM_DIR / filename
    if not path.exists():
        return
    d = json.loads(path.read_text(encoding="utf-8"))
    for kf in d["keyframes"]:
        m = min_body_y(kf["parts"], include_torso=include_torso)
        shift_parts_y(kf["parts"], -m + margin)
    path.write_text(json.dumps(d, indent=2), encoding="utf-8")
    print(f"Grounded {filename} (include_torso={include_torso})")


def normalize_vault_and_trim_kong():
    # 1. vault_jumpover: remove the progressive artificial +1.37 block Torso lift inside the clip
    # because Minecraft's physics smoothly steps the player UP onto the 1-block obstacle!
    vp = ANIM_DIR / "vault_jumpover.json"
    if vp.exists():
        d = json.loads(vp.read_text(encoding="utf-8"))
        kfs = d["keyframes"]
        base_ty = kfs[0]["parts"]["Torso"]["translation"][1]
        for kf in kfs:
            cur_ty = kf["parts"]["Torso"]["translation"][1]
            # Keep only a natural 0.25-block hip tuck clearance during mid-vault instead of +1.37 lift
            excess = (cur_ty - base_ty) * 0.78
            shift_parts_y(kf["parts"], -excess)
            # Also neutralize excessive backwards Z drift
            for pdata in kf["parts"].values():
                pdata["translation"][2] = round(pdata["translation"][2] * 0.35, 5)
        vp.write_text(json.dumps(d, indent=2), encoding="utf-8")
        print("Normalized vault_jumpover.json height & Z offset")

    # 2. kong_vault: keep only the crisp active vault ticks (0..11) instead of 100t dead tail!
    kp = ANIM_DIR / "kong_vault.json"
    if kp.exists():
        d = json.loads(kp.read_text(encoding="utf-8"))
        active_kfs = [kf for kf in d["keyframes"] if kf["tick"] <= 11]
        if len(active_kfs) >= 4:
            d["keyframes"] = active_kfs
            d["duration_ticks"] = active_kfs[-1]["tick"]
            for kf in d["keyframes"]:
                m = min_body_y(kf["parts"], include_torso=False)
                if m > 0.05:
                    shift_parts_y(kf["parts"], -m * 0.5)
            kp.write_text(json.dumps(d, indent=2), encoding="utf-8")
            print(f"Trimmed kong_vault.json -> {d['duration_ticks']}t")


def make_articulated_pose(head_e, torso_e, la_e, ra_e, ll_e, rl_e, torso_y=1.05469, torso_lean_offset_z=0.0):
    """Build a physically coherent connected R6/MC pose around Torso center."""
    q_t = quat_from_euler_xyz(*torso_e)
    t_pos = [0.0, torso_y, torso_lean_offset_z]

    def attach(joint_on_torso, local_offset_to_center, child_euler):
        q_c = quat_mul(q_t, quat_from_euler_xyz(*child_euler))
        j_world = qrot(q_t, joint_on_torso)
        c_off = qrot(q_c, local_offset_to_center)
        return {
            "translation": [
                round(t_pos[0] + j_world[0] + c_off[0], 5),
                round(t_pos[1] + j_world[1] + c_off[1], 5),
                round(t_pos[2] + j_world[2] + c_off[2], 5),
            ],
            "rotation": q_c,
            "scale": [1.0, 1.0, 1.0],
        }

    # MC_PIXEL: Torso is 8x12x4 centered at torso_y (~18 px = 1.05469).
    # Note: In our converter space, +X is Left Arm side, -X is Right Arm side, -Z is Forward, +Y is Up!
    # Wait: let's match idle.json/run.json exact coords: Left Arm X = +0.35156 (6 px), Right Arm X = -0.35156 (-6 px),
    # Left Leg X = +0.11719 (+2 px), Right Leg X = -0.11719 (-2 px), -Z is forward (positive X rotation tilts feet backward or forward -> check run.json!).
    # Look at run.json: at t=0, LA rotation qx=+0.5877 (+72 deg X) has z=-0.174 (forward!). So +X rotation swings LIMB FORWARD (-Z)!
    parts = {
        "Torso": {"translation": [round(v, 5) for v in t_pos], "rotation": q_t, "scale": [1.0, 1.0, 1.0]},
        "Head": attach((0.0, 6 * MC_PIXEL, 0.0), (0.0, 4 * MC_PIXEL, 0.0), head_e),
        "Left Arm": attach((6 * MC_PIXEL, 4 * MC_PIXEL, 0.0), (0.0, -4 * MC_PIXEL, 0.0), la_e),
        "Right Arm": attach((-6 * MC_PIXEL, 4 * MC_PIXEL, 0.0), (0.0, -4 * MC_PIXEL, 0.0), ra_e),
        "Left Leg": attach((2 * MC_PIXEL, -6 * MC_PIXEL, 0.0), (0.0, -6 * MC_PIXEL, 0.0), ll_e),
        "Right Leg": attach((-2 * MC_PIXEL, -6 * MC_PIXEL, 0.0), (0.0, -6 * MC_PIXEL, 0.0), rl_e),
    }
    return parts


def build_athletic_jump_and_dive():
    # Regra verificada no espaco horizon_r6_anim_v1 (+Y cima, +Z frente, +X esquerda):
    # - Em torno de +X: +theta inclina a CABECA/TORSO para FRENTE (+Z); -theta inclina para TRAS (-Z).
    # - Um membro apontando para BAIXO (0, -1, 0): -theta balanca o membro para FRENTE (+Z); +theta para TRAS (-Z).

    # 1. Pulo atletico (joelho da frente sobe com energia, braco oposto acompanha, leve inclinacao a frente)
    for side in ("l", "r"):
        s = 1.0 if side == "l" else -1.0
        frames_spec = [
            # tick, head, torso, leftArm, rightArm, leftLeg, rightLeg, torsoY, torsoZ
            (0, (-8, 0, 0), (10, 0, 0), (26 * s, 0, 8), (-34 * s, 0, -8), (-34 * s, 0, 3), (26 * s, 0, -3), 1.02, 0.02),
            (3, (-4, 0, 0), (14, 5 * s, 0), (34 * s, 0, 12), (-52 * s, 0, -12), (-48 * s, 0, 4), (34 * s, 0, -4), 1.12, 0.04),
            (6, (2, 0, 0), (9, 3 * s, 0), (18 * s, 0, 15), (-40 * s, 0, -15), (-38 * s, 0, 4), (20 * s, 0, -4), 1.14, 0.03),
            (10, (4, 0, 0), (4, 0, 0), (-12, 0, 18), (-16, 0, -18), (-22 * s, 0, 3), (12 * s, 0, -3), 1.10, 0.01),
        ]
        kfs = []
        for t, h, tr, la, ra, ll, rl, ty, tz in frames_spec:
            kfs.append({
                "tick": t,
                "interpolation_duration": 1,
                "parts": make_articulated_pose(h, tr, la, ra, ll, rl, torso_y=ty, torso_lean_offset_z=tz),
            })
        out = {
            "format": "horizon_r6_anim_v1",
            "name": f"parkour_jump_{side}",
            "loop": False,
            "duration_ticks": 10,
            "stud_to_block": 0.3515625,
            "footstep_ticks": [],
            "keyframes": kfs,
        }
        (ANIM_DIR / f"parkour_jump_{side}.json").write_text(json.dumps(out, indent=2), encoding="utf-8")

    # 2. Parkour Air Dive: corpo mergulha quase horizontal (+72 deg frente),
    # bracos estendidos bem para FRENTE (-148 deg rel ao torso -> apontando na direcao do mergulho!),
    # pernas alinhadas atras, cabeca erguida olhando a frente!
    dive_specs = [
        (0, (-22, 0, 0), (38, 0, 0), (-110, 0, 14), (-110, 0, -14), (8, 0, 3), (12, 0, -3), 1.02, 0.04),
        (2, (-48, 0, 0), (74, 0, 0), (-150, 0, 16), (-150, 0, -16), (6, 0, 4), (14, 0, -4), 0.72, 0.12),
        (5, (-50, 0, 0), (78, 0, 0), (-148, 0, 14), (-148, 0, -14), (2, 0, 3), (10, 0, -3), 0.68, 0.12),
        (9, (-44, 0, 0), (70, 0, 0), (-138, 0, 12), (-138, 0, -12), (-6, 0, 3), (4, 0, -3), 0.70, 0.10),
    ]
    dive_kfs = []
    for t, h, tr, la, ra, ll, rl, ty, tz in dive_specs:
        dive_kfs.append({
            "tick": t,
            "interpolation_duration": 1,
            "parts": make_articulated_pose(h, tr, la, ra, ll, rl, torso_y=ty, torso_lean_offset_z=tz),
        })
    dive_out = {
        "format": "horizon_r6_anim_v1",
        "name": "parkour_dive",
        "loop": False,
        "duration_ticks": 9,
        "stud_to_block": 0.3515625,
        "footstep_ticks": [],
        "keyframes": dive_kfs,
    }
    (ANIM_DIR / "parkour_dive.json").write_text(json.dumps(dive_out, indent=2), encoding="utf-8")

    # 3. Clean Parkour Step-Vault (athletic 1-block hurdle with upright chest & forward knee drive — zero crooked leg twist!)
    vault_specs = [
        (0, (-6, 0, 0), (16, 0, 0), (-36, 0, 10), (28, 0, -10), (-58, 0, 3), (32, 0, -3), 1.04, 0.04),
        (2, (-2, 0, 0), (20, 4, 0), (-48, 0, 12), (34, 0, -12), (-68, 0, 4), (18, 0, -4), 1.14, 0.05),
        (5, (2, 0, 0), (14, 2, 0), (-22, 0, 10), (-42, 0, -10), (-18, 0, 3), (-44, 0, -3), 1.12, 0.04),
        (7, (0, 0, 0), (6, 0, 0), (-12, 0, 6), (-14, 0, -6), (-10, 0, 2), (8, 0, -2), 1.06, 0.01),
    ]
    vault_kfs = []
    for t, h, tr, la, ra, ll, rl, ty, tz in vault_specs:
        vault_kfs.append({
            "tick": t,
            "interpolation_duration": 1,
            "parts": make_articulated_pose(h, tr, la, ra, ll, rl, torso_y=ty, torso_lean_offset_z=tz),
        })
    vault_out = {
        "format": "horizon_r6_anim_v1",
        "name": "parkour_vault",
        "loop": False,
        "duration_ticks": 7,
        "stud_to_block": 0.3515625,
        "footstep_ticks": [],
        "keyframes": vault_kfs,
    }
    (ANIM_DIR / "parkour_vault.json").write_text(json.dumps(vault_out, indent=2), encoding="utf-8")
    print("Generated clean parkour_vault, parkour_jump_l, parkour_jump_r, and parkour_dive")


if __name__ == "__main__":
    ground_animation("crouch_idle.json", include_torso=False, margin=0.0)
    ground_animation("crouch_walk.json", include_torso=False, margin=0.0)
    ground_animation("slide_loop.json", include_torso=True, margin=0.02)
    ground_animation("land_lite.json", include_torso=False, margin=0.0)
    ground_animation("roll.json", include_torso=True, margin=0.02)
    normalize_vault_and_trim_kong()
    build_athletic_jump_and_dive()
