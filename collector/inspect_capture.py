#!/usr/bin/env python3
"""Summarize capture metadata without printing addresses or packet contents.

Only classic pcap with Ethernet or Linux cooked v2 IPv4 frames is supported.
Port filters identify traffic, not the process or purpose of an individual packet.
"""
import argparse
import collections
import math
import struct
from pathlib import Path


def inspect(path: Path):
    stats = collections.defaultdict(lambda: {"packets": 0, "bytes": 0, "values": collections.Counter()})
    frames = collections.defaultdict(lambda: {"commands": collections.Counter(), "exact": collections.Counter(),
                                             "push_bytes": 0, "push_values": collections.Counter()})
    with path.open("rb") as f:
        header = f.read(24)
        if len(header) != 24:
            raise ValueError("Incomplete pcap header")
        magic = header[:4]
        if magic in (b"\xd4\xc3\xb2\xa1", b"\x4d\x3c\xb2\xa1"):
            order = "<"
        elif magic in (b"\xa1\xb2\xc3\xd4", b"\xa1\xb2\x3c\x4d"):
            order = ">"
        else:
            raise ValueError("Unsupported capture format (expected classic pcap)")
        link = struct.unpack(order + "I", header[20:24])[0]
        if link not in (1, 276):
            raise ValueError(f"Unsupported link type: {link}")
        while True:
            record = f.read(16)
            if not record:
                break
            if len(record) != 16:
                raise ValueError("Incomplete packet header")
            _, _, size, _ = struct.unpack(order + "IIII", record)
            frame = f.read(size)
            if len(frame) != size:
                raise ValueError("Incomplete packet")
            link_len, protocol_offset = (14, 12) if link == 1 else (20, 0)
            if len(frame) < link_len + 20 or frame[protocol_offset:protocol_offset + 2] != b"\x08\x00":
                continue
            ip = frame[link_len:]
            ihl = (ip[0] & 15) * 4
            if ihl < 20 or len(ip) < ihl + 8 or (struct.unpack("!H", ip[6:8])[0] & 0x1FFF):
                continue
            proto = ip[9]
            if proto not in (6, 17):
                continue
            src, dst = struct.unpack("!HH", ip[ihl:ihl + 4])
            matches = [port for port in (4050, 10004, 443) if port in (src, dst)]
            if not matches:
                continue
            port = matches[0]
            kind = "UDP" if proto == 17 else "TCP"
            st = stats[(kind, port)]
            st["packets"] += 1
            if proto == 17:
                udp_len = struct.unpack("!H", ip[ihl + 4:ihl + 6])[0]
                payload = ip[ihl + 8:ihl + udp_len]
                st["bytes"] += len(payload)
                st["values"].update(payload)
                if port in (4050, 10004) and len(payload) >= 24:
                    direction = "out" if dst == port else "in"
                    fs = frames[(port, direction)]
                    _, cmd, _, _, _, _, _, data_len = struct.unpack("<IBBHIIII", payload[:24])
                    fs["commands"][cmd] += 1
                    if data_len == len(payload) - 24:
                        fs["exact"][cmd] += 1
                        if cmd == 81:
                            fs["push_bytes"] += data_len
                            fs["push_values"].update(payload[24:])
    for (kind, port), st in sorted(stats.items()):
        size = st["bytes"]
        entropy = -sum((n / size) * math.log2(n / size) for n in st["values"].values()) if size else 0
        print(f"{kind} port {port}: packets={st['packets']} udp_payload_bytes={size} "
              f"udp_byte_entropy={entropy:.2f}")
    for (port, direction), fs in sorted(frames.items()):
        size = fs["push_bytes"]
        entropy = -sum((n / size) * math.log2(n / size) for n in fs["push_values"].values()) if size else 0
        print(f"KCP-like port={port} direction={direction} commands={dict(fs['commands'])} "
              f"exact_length={dict(fs['exact'])} cmd81_bytes={size} cmd81_entropy={entropy:.2f}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("capture", type=Path)
    inspect(parser.parse_args().capture)
