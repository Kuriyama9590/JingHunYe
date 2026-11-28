"""Bind in-game portrait paths to verified role IDs without executing game code."""
import ast
import struct
import zlib
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def hero_table(camp):
    part = "defender" if camp == "hunter" else "attacker"
    source = ROOT / f"reverse/recovered/base_marshaled/data/client/identity_v_{part}_hero_data.py"
    tree = ast.parse(source.read_text(encoding="utf-8"))
    blob = next(ast.literal_eval(node.value) for node in tree.body if isinstance(node, ast.Assign)
                and any(isinstance(t, ast.Name) and t.id == "bin_str" for t in node.targets))
    checksum = next(ast.literal_eval(node.value) for node in tree.body if isinstance(node, ast.Assign)
                    and any(isinstance(t, ast.Name) and t.id == "bin_str_hash" for t in node.targets))
    if zlib.crc32(blob) != checksum & 0xffffffff:
        raise ValueError("Hero resource table checksum failed")
    count = struct.unpack_from("<I", blob)[0]
    offsets = struct.unpack_from("<" + "I" * (count + 1), blob, 4)
    start = 4 + 4 * (count + 1)
    body = start + offsets[-1]
    strings = [blob[start + offsets[i]:start + offsets[i + 1]].decode("utf-8") for i in range(count)]

    def varint(position):
        value = 0
        for shift in range(0, 35, 7):
            byte = blob[body + position]
            position += 1
            value |= (byte & 127) << shift
            if not byte & 128:
                return value, position
        raise ValueError("Invalid resource varint")

    root = struct.unpack_from("<I", blob, body)[0]
    if blob[body + root:body + root + 3] != b"\x76\x01\x0b":
        raise ValueError("Unsupported hero root")
    count, position = varint(root + 3)
    position += count * 8
    nodes = []
    for _ in range(count):
        key, position = varint(position)
        row, position = varint(position)
        nodes.append((key, row))
    result = []
    for key, row in nodes:
        if blob[body + row] != 0x96:
            raise ValueError("Unsupported hero row")
        schema, position = varint(row + 1)
        fields = blob[body + schema]
        if blob[body + schema + 1] != 0:
            raise ValueError("Unsupported hero schema")
        schema_position = schema + 2
        decoded = {}
        for _ in range(fields):
            field, schema_position = varint(schema_position)
            kind, schema_position = varint(schema_position)
            if kind not in (1, 3, 5, 11):
                raise ValueError("Unsupported hero field")
            value, position = varint(position)
            decoded[strings[field]] = strings[value] if kind == 5 else value
        if decoded["hero_id"] != key:
            raise ValueError("Hero ID does not match resource row")
        paths = {k: v for k, v in decoded.items() if isinstance(v, str) and v.endswith(".png")}
        result.append({"camp": camp, "hero_id": key, "localized_name_key": decoded["card_name"], "resources": paths})
    return result
