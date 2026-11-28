"""Decode verified game KTX textures to PNG and bind each avatar by hero ID."""
import hashlib
import json
import struct
import sys
from pathlib import Path

from PIL import Image

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "reverse/deps"))
import texture2ddecoder
from game_poster_assets import hero_table

BLOCKS = [(4, 4), (5, 4), (5, 5), (6, 5), (6, 6), (8, 5), (8, 6),
          (8, 8), (10, 5), (10, 6), (10, 8), (10, 10), (12, 10), (12, 12)]
ASSETS = ROOT / "collector/data/poster_assets"


def decode(payload):
    if payload[:12] != b"\xabKTX 11\xbb\r\n\x1a\n":
        raise ValueError("Expected KTX1 texture")
    endian, gl_type, _, _, internal, _, width, height, depth, arrays, faces, levels, metadata = struct.unpack_from("<13I", payload, 12)
    if endian != 0x04030201 or gl_type != 0 or depth or arrays or faces != 1 or not levels:
        raise ValueError("Unsupported KTX layout")
    offset = 64 + metadata
    length = struct.unpack_from("<I", payload, offset)[0]
    packed = payload[offset + 4:offset + 4 + length]
    if len(packed) != length:
        raise ValueError("Truncated texture")
    if 0x93B0 <= internal <= 0x93BD:
        x, y = BLOCKS[internal - 0x93B0]
        pixels = texture2ddecoder.decode_astc(packed, width, height, x, y)
    elif internal in (0x9278, 0x9279):
        pixels = texture2ddecoder.decode_etc2a8(packed, width, height)
    else:
        raise ValueError("Unsupported texture format: " + hex(internal))
    return Image.frombytes("RGBA", (width, height), pixels, "raw", "BGRA")


def main():
    native = ASSETS / "native"
    report = json.loads((native / "codex_poster_asset_result.json").read_text(encoding="utf-8"))
    if report.get("errors") or report.get("error") or len(report["files"]) != 46:
        raise ValueError("Game art export is incomplete")
    manifest = {"source": "installed com.netease.party game art via cc.FileUtils", "files": {}, "roles": {}}
    for path, info in report["files"].items():
        payload = (native / info["file"]).read_bytes()
        if hashlib.sha256(payload).hexdigest() != info["sha256"]:
            raise ValueError("Native texture checksum failed: " + path)
        image = decode(payload)
        target = ASSETS / info["file"]
        image.save(target, optimize=True)
        manifest["files"][path] = {"file": target.name, "width": image.width, "height": image.height,
                                   "native_sha256": info["sha256"],
                                   "png_sha256": hashlib.sha256(target.read_bytes()).hexdigest()}
    for camp in ("hunter", "survivor"):
        for hero in hero_table(camp):
            paths = hero["resources"]
            icon = next(paths[field] for field in ("small_head_icon", "head_icon", "battle_head_icon") if field in paths)
            card = next((p for p in paths.values() if p.endswith("_card.png")), icon)
            manifest["roles"][camp + ":" + str(hero["hero_id"])] = {
                "icon": manifest["files"][icon]["file"], "card": manifest["files"][card]["file"],
                "name_key": hero["localized_name_key"], "game_resources": paths,
            }
    (ASSETS / "avatars.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps({"images": len(manifest["files"]), "roles": len(manifest["roles"]),
                      "example": {k: manifest["roles"][k] for k in ("hunter:8", "survivor:5")}}, ensure_ascii=False))


if __name__ == "__main__":
    main()
