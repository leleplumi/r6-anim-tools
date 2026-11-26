#!/usr/bin/env python3
"""
Gera o Resource Pack de testes R6 (Etapa 3A: 6 cubos coloridos direcionais)
em `resourcepacks/r6-test-pack.zip` e atualiza `resource-pack-sha1` em `server.toml`.
"""

from __future__ import annotations

import hashlib
import json
import re
import struct
import zipfile
import zlib
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parents[1]
OUT_ZIP = BASE_DIR / "resourcepacks" / "r6-test-pack.zip"
SERVER_TOML = BASE_DIR / "server.toml"

# Dimensões em unidades de modelo [0..16] (16 unidades = 1.0 bloco)
# Proporções exatas de um player Minecraft Java normal (escala vanilla 0.9375 -> 1 px = 0.9375 unidades):
#   Head:  8x8x8 px   -> 7.5 x 7.5 x 7.5
#   Torso: 8x12x4 px  -> 7.5 x 11.25 x 3.75
#   Arms/Legs: 4x12x4 -> 3.75 x 11.25 x 3.75
PARTS: dict[str, dict] = {
    "head": {
        "size": (7.5, 7.5, 7.5),
        "front_rgb": (255, 213, 79),    # Amarelo claro (rosto na face north)
        "side_rgb": (245, 178, 36),
        "back_rgb": (196, 132, 18),
        "accent_rgb": (30, 35, 45),     # Olhos / visor
        "is_head": True,
    },
    "torso": {
        "size": (7.5, 11.25, 3.75),
        "front_rgb": (41, 182, 246),    # Azul ciano na frente
        "side_rgb": (25, 138, 204),
        "back_rgb": (17, 94, 148),
        "accent_rgb": (240, 248, 255),  # Marca 'F' no peito
    },
    "left_arm": {
        "size": (3.75, 11.25, 3.75),
        "front_rgb": (102, 187, 106),   # Verde
        "side_rgb": (67, 160, 71),
        "back_rgb": (46, 125, 50),
        "accent_rgb": (200, 230, 201),  # Punho
    },
    "right_arm": {
        "size": (3.75, 11.25, 3.75),
        "front_rgb": (239, 83, 80),     # Vermelho
        "side_rgb": (229, 57, 53),
        "back_rgb": (183, 28, 28),
        "accent_rgb": (255, 205, 210),  # Punho
    },
    "left_leg": {
        "size": (3.75, 11.25, 3.75),
        "front_rgb": (171, 71, 188),    # Roxo
        "side_rgb": (142, 36, 170),
        "back_rgb": (106, 27, 154),
        "accent_rgb": (225, 190, 231),  # Bota
    },
    "right_leg": {
        "size": (3.75, 11.25, 3.75),
        "front_rgb": (255, 167, 38),    # Laranja
        "side_rgb": (245, 124, 0),
        "back_rgb": (230, 81, 0),
        "accent_rgb": (255, 224, 178),  # Bota
    },
}


def encode_png_rgba(width: int, height: int, rows: list[bytes]) -> bytes:
    def chunk(tag: bytes, data: bytes) -> bytes:
        return struct.pack(">I", len(data)) + tag + data + struct.pack(">I", zlib.crc32(tag + data) & 0xFFFFFFFF)

    raw = b"".join(b"\x00" + r for r in rows)
    ihdr = struct.pack(">IIBBBBB", width, height, 8, 6, 0, 0, 0)
    idat = zlib.compress(raw, level=9)
    return b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", ihdr) + chunk(b"IDAT", idat) + chunk(b"IEND", b"")


def make_part_texture(spec: dict) -> bytes:
    """
    Gera textura 32x32 dividida em 4 quadrantes 16x16:
      (0,0)-(15,15):   Frente (north, UV [0,0,8,8])
      (16,0)-(31,15):  Lados/Topo (UV [8,0,16,8])
      (0,16)-(15,31):  Costas (south, UV [0,8,8,16])
      (16,16)-(31,31): Base/Detalhe (UV [8,8,16,16])
    """
    w, h = 32, 32
    grid = [[(0, 0, 0, 255) for _ in range(w)] for _ in range(h)]

    fr = (*spec["front_rgb"], 255)
    sd = (*spec["side_rgb"], 255)
    bk = (*spec["back_rgb"], 255)
    ac = (*spec["accent_rgb"], 255)

    for y in range(h):
        for x in range(w):
            if x < 16 and y < 16:
                c = fr
                if x in (0, 15) or y in (0, 15):
                    c = sd
            elif x >= 16 and y < 16:
                c = sd
                if x in (16, 31) or y in (0, 15):
                    c = bk
            elif x < 16 and y >= 16:
                c = bk
            else:
                c = ac

            grid[y][x] = c

    # Desenho na frente (0..15, 0..15)
    if spec.get("is_head"):
        # Dois olhos e boca no quadrante frontal
        for dy in range(5, 8):
            for dx in (3, 4, 5, 10, 11, 12):
                grid[dy][dx] = ac
        for dx in range(5, 11):
            grid[11][dx] = ac
    elif spec is PARTS["torso"]:
        # Letra 'F' branca no peito para validar orientação frontal
        for dy in range(3, 13):
            grid[dy][5] = ac
            grid[dy][6] = ac
        for dx in range(7, 12):
            grid[3][dx] = ac
            grid[4][dx] = ac
        for dx in range(7, 10):
            grid[7][dx] = ac
    else:
        # Faixa de punho/bota na parte inferior da frente
        for dy in range(12, 15):
            for dx in range(2, 14):
                grid[dy][dx] = ac

    rows = [b"".join(struct.pack("BBBB", *px) for px in row) for row in grid]
    return encode_png_rgba(w, h, rows)


def make_item_def(part_name: str) -> str:
    return json.dumps({
        "model": {
            "type": "minecraft:model",
            "model": f"r6:item/{part_name}",
        }
    }, indent=2)


def make_item_model(part_name: str, size: tuple[float, float, float]) -> str:
    sx, sy, sz = size
    fx, fy, fz = 8.0 - sx * 0.5, 8.0 - sy * 0.5, 8.0 - sz * 0.5
    tx, ty, tz = 8.0 + sx * 0.5, 8.0 + sy * 0.5, 8.0 + sz * 0.5
    model = {
        "textures": {
            "0": f"r6:item/{part_name}",
            "particle": f"r6:item/{part_name}",
        },
        "elements": [
            {
                "from": [round(fx, 4), round(fy, 4), round(fz, 4)],
                "to": [round(tx, 4), round(ty, 4), round(tz, 4)],
                "faces": {
                    # Em ItemDisplayRenderer, o modelo é rotacionado 180° em Y,
                    # então a face "north" (-Z) aponta para a frente do jogador!
                    "north": {"uv": [0, 0, 8, 8], "texture": "#0"},
                    "south": {"uv": [0, 8, 8, 16], "texture": "#0"},
                    "east":  {"uv": [8, 0, 16, 8], "texture": "#0"},
                    "west":  {"uv": [8, 0, 16, 8], "texture": "#0"},
                    "up":    {"uv": [8, 0, 16, 8], "texture": "#0"},
                    "down":  {"uv": [8, 8, 16, 16], "texture": "#0"},
                },
            }
        ],
    }
    return json.dumps(model, indent=2)


def main() -> int:
    OUT_ZIP.parent.mkdir(parents=True, exist_ok=True)
    pack_mcmeta = {
        "pack": {
            "pack_format": 64,
            "supported_formats": [15, 120],
            "min_format": 15,
            "max_format": 120,
            "description": "R6 Lab - Rig de 6 cubos (Etapa 3A)",
        }
    }

    with zipfile.ZipFile(OUT_ZIP, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        zf.writestr("pack.mcmeta", json.dumps(pack_mcmeta, indent=2))
        for part_name, spec in PARTS.items():
            zf.writestr(f"assets/r6/items/{part_name}.json", make_item_def(part_name))
            zf.writestr(f"assets/r6/models/item/{part_name}.json", make_item_model(part_name, spec["size"]))
            zf.writestr(f"assets/r6/textures/item/{part_name}.png", make_part_texture(spec))

    sha1 = hashlib.sha1(OUT_ZIP.read_bytes()).hexdigest()
    print(f"Resource Pack gerado: {OUT_ZIP} (SHA-1: {sha1})")

    if SERVER_TOML.exists():
        text = SERVER_TOML.read_text(encoding="utf-8")
        new_text = re.sub(
            r'resource-pack-sha1\s*=\s*"[^"]*"',
            f'resource-pack-sha1 = "{sha1}"',
            text,
        )
        SERVER_TOML.write_text(new_text, encoding="utf-8")
        print(f"Atualizado resource-pack-sha1 em {SERVER_TOML}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
