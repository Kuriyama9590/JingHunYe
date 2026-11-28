#!/usr/bin/env python3
"""Offline pcap analysis. Outputs metadata, never credentials or raw payloads.

IPv4 Ethernet (including VLAN) and Linux cooked v2 are supported. KCP-like
sequence runs are diagnostic byte streams, not verified application messages.
No requests are replayed and no decryption is attempted.
"""
import argparse
import collections
import hashlib
import json
import math
import struct
import zlib
from pathlib import Path

WORDS = ("leaderboard", "ranking", "rank_list", "ranklist", "player_id",
         "排行榜", "巅峰", "追捕", "逃生")
MARKERS = [(word, word.encode(enc)) for word in WORDS
           for enc in ("utf-8", "utf-16le", "utf-16be")]


def entropy(data):
    counts = collections.Counter(data)
    return round(-sum(n / len(data) * math.log2(n / len(data))
                      for n in counts.values()), 4) if data else 0


def packets(path, meta):
    with path.open("rb") as f:
        h = f.read(24)
        formats = {b"\xd4\xc3\xb2\xa1": ("<", 1e6),
                   b"\xa1\xb2\xc3\xd4": (">", 1e6),
                   b"\x4d\x3c\xb2\xa1": ("<", 1e9),
                   b"\xa1\xb2\x3c\x4d": (">", 1e9)}
        if len(h) != 24 or h[:4] not in formats:
            raise ValueError(f"{path.name}: expected classic pcap")
        order, scale = formats[h[:4]]
        link = struct.unpack(order + "I", h[20:24])[0]
        if link not in (1, 276):
            raise ValueError(f"Unsupported link type {link}")
        meta["link_type"] = link
        while rh := f.read(16):
            if len(rh) != 16:
                raise ValueError("Truncated pcap record header")
            sec, sub, size, original = struct.unpack(order + "IIII", rh)
            frame = f.read(size)
            if len(frame) != size:
                raise ValueError("Truncated pcap record")
            meta["packets"] += 1
            meta["snaplen_truncated"] += size < original
            stamp = sec + sub / scale
            meta["first_timestamp"] = min(meta.get("first_timestamp", stamp), stamp)
            meta["last_timestamp"] = max(meta.get("last_timestamp", stamp), stamp)
            off, ether = (14, frame[12:14]) if link == 1 else (20, frame[:2])
            while ether in (b"\x81\x00", b"\x88\xa8") and len(frame) >= off + 4:
                ether, off = frame[off + 2:off + 4], off + 4
            if ether != b"\x08\x00":
                meta["non_ipv4_skipped"] += 1
                continue
            ip = frame[off:]
            if len(ip) < 20 or ip[0] >> 4 != 4:
                meta["malformed_skipped"] += 1
                continue
            ihl, total = (ip[0] & 15) * 4, int.from_bytes(ip[2:4], "big")
            if ihl < 20 or total < ihl or len(ip) < total:
                meta["malformed_skipped"] += 1
                continue
            if int.from_bytes(ip[6:8], "big") & 0x3fff:
                meta["ip_fragments_skipped"] += 1
                continue
            seg, proto = ip[ihl:total], ip[9]
            if proto not in (6, 17):
                meta["other_ip_protocol_skipped"] += 1
                continue
            minimum = 20 if proto == 6 else 8
            if len(seg) < minimum:
                meta["malformed_skipped"] += 1
                continue
            src, dst = struct.unpack("!HH", seg[:4])
            seq = None
            if proto == 6:
                header_len = (seg[12] >> 4) * 4
                if header_len < 20 or header_len > len(seg):
                    meta["malformed_skipped"] += 1
                    continue
                seq = (int.from_bytes(seg[4:8], "big") + bool(seg[13] & 2)) & 0xffffffff
                payload = seg[header_len:]
            else:
                udp_len = int.from_bytes(seg[4:6], "big")
                if udp_len < 8 or udp_len > len(seg):
                    meta["malformed_skipped"] += 1
                    continue
                payload = seg[8:udp_len]
            yield stamp, (proto, ip[12:16], ip[16:20], src, dst), seq, payload


def tcp_runs(parts):
    """Return contiguous runs, dropping overlap (first observed byte wins)."""
    if not parts:
        return []
    anchor = parts[0][0]
    ordered = sorted((((seq - anchor + 2**31) % 2**32 - 2**31, data)
                      for seq, data in parts), key=lambda item: item[0])
    runs, current, end = [], bytearray(), None
    for seq, data in ordered:
        if end is None or seq > end:
            if current:
                runs.append(bytes(current))
            current, end = bytearray(data), seq + len(data)
        elif seq + len(data) > end:
            current.extend(data[end - seq:])
            end = seq + len(data)
    if current:
        runs.append(bytes(current))
    return runs


def sequence_runs(parts):
    if not parts:
        return []
    anchor = next(iter(parts))
    ordered = sorted(parts, key=lambda n: (n - anchor) & 0xffffffff)
    runs, current, previous = [], bytearray(), None
    for sn in ordered:
        if previous is not None and sn != (previous + 1) & 0xffffffff:
            runs.append(bytes(current))
            current = bytearray()
        current.extend(parts[sn])
        previous = sn
    if current:
        runs.append(bytes(current))
    return runs


def kcp_like_frames(data):
    """Sample-derived variant hypothesis; reject a datagram unless fully parsed.

    Commands 81/88 use the declared body length. Command 86 occupies 24 bytes
    in these samples and may precede another frame; its last word is NOT a
    length. This does not identify what command 86 or 88 means.
    """
    pos, frames = 0, []
    while pos < len(data):
        if len(data) - pos < 24 or data[pos:pos + 4] != data[:4]:
            return None
        _, cmd, frg, _, _, sn, _, size = struct.unpack("<IBBHIIII", data[pos:pos + 24])
        if cmd not in (81, 86, 88):
            return None
        end = pos + 24 + (size if cmd in (81, 88) else 0)
        if end > len(data):
            return None
        frames.append((cmd, frg, sn, data[pos + 24:end]))
        pos = end
    return frames or None


def inspect_bytes(data, findings, decompress=False):
    lower = data.lower()
    for word, marker in MARKERS:
        if marker in lower:
            findings["marker_hits"][word] += 1
    if not decompress:
        return
    # Probe only a bounded header area. A successful result must reach the end
    # of a zlib/gzip stream; chance magic-byte matches do not count as success.
    for off in range(min(33, max(0, len(data) - 2))):
        head = data[off:off + 2]
        gzip = head == b"\x1f\x8b"
        zheader = head[0] & 15 == 8 and head[0] >> 4 <= 7 and int.from_bytes(head, "big") % 31 == 0
        if not (gzip or zheader):
            continue
        try:
            decoder = zlib.decompressobj(31 if gzip else 15)
            clear = decoder.decompress(data[off:], 4 * 1024 * 1024)
            if decoder.eof and clear:
                findings["complete_compressed_streams"] += 1
                inspect_bytes(clear, findings)
        except zlib.error:
            pass


def sni_from_hello(body):
    """Read server_name extension of a TLS ClientHello; never emit other data."""
    try:
        pos = 34
        pos += 1 + body[pos]
        pos += 2 + int.from_bytes(body[pos:pos + 2], "big")
        pos += 1 + body[pos]
        end = pos + 2 + int.from_bytes(body[pos:pos + 2], "big")
        pos += 2
        if end > len(body):
            return []
        while pos + 4 <= end:
            kind, size = struct.unpack("!HH", body[pos:pos + 4])
            ext = body[pos + 4:pos + 4 + size]
            pos += 4 + size
            if kind == 0:
                names, p = [], 2
                while p + 3 <= len(ext):
                    typ, n = ext[p], int.from_bytes(ext[p + 1:p + 3], "big")
                    name = ext[p + 3:p + 3 + n]
                    if typ == 0 and len(name) == n:
                        value = name.decode("ascii")
                        if value and all(c.isalnum() or c in ".-" for c in value):
                            names.append(value)
                    p += 3 + n
                return names
    except (IndexError, ValueError, struct.error):
        pass
    return []


def tls_info(runs):
    counts, domains, app_bytes = collections.Counter(), set(), 0
    for data in runs:
        pos, handshakes = 0, bytearray()
        while pos + 5 <= len(data):
            kind, version, size = struct.unpack("!BHH", data[pos:pos + 5])
            if kind not in (20, 21, 22, 23) or version not in (0x301, 0x302, 0x303) or size > 18432:
                break
            if pos + 5 + size > len(data):
                break
            body = data[pos + 5:pos + 5 + size]
            counts[kind] += 1
            if kind == 23:
                app_bytes += size
            elif kind == 22:
                handshakes.extend(body)
                while len(handshakes) >= 4:
                    n = int.from_bytes(handshakes[1:4], "big")
                    if len(handshakes) < n + 4:
                        break
                    if handshakes[0] == 1:
                        domains.update(sni_from_hello(handshakes[4:4 + n]))
                    del handshakes[:4 + n]
            pos += 5 + size
    return {"complete_records_by_type": dict(counts), "application_record_bytes": app_bytes,
            "sni_domains": sorted(domains)}


def analyze(path):
    meta = collections.defaultdict(int)
    tcp = collections.defaultdict(list)
    push = collections.defaultdict(dict)
    udp = {}
    timeline = collections.defaultdict(lambda: {"packets": 0, "payload_bytes": 0, "push_bytes": 0, "cmd88_bytes": 0})
    ports = collections.defaultdict(lambda: {"packets": 0, "payload_bytes": 0})
    findings = {"marker_hits": collections.Counter(), "complete_compressed_streams": 0}
    for stamp, flow, seq, data in packets(path, meta):
        proto, _, _, src, dst = flow
        service = src if src in (4050, 10004, 443) else dst if dst in (4050, 10004, 443) else min(src, dst)
        key = f"{'TCP' if proto == 6 else 'UDP'}:{service}"
        ports[key]["packets"] += 1
        ports[key]["payload_bytes"] += len(data)
        inspect_bytes(data, findings)
        if proto == 6 and data:
            tcp[flow].append((seq, data))
        if proto != 17 or service not in (4050, 10004):
            continue
        direction = "in" if src == service else "out"
        label = f"{service}:{direction}"
        stats = udp.setdefault(label, {"commands": collections.Counter(),
                                      "push_sizes": collections.Counter(), "fragment_flags": collections.Counter(),
                                      "push_frames": 0, "cmd88_bytes": 0, "compound_datagrams": 0,
                                      "unparsed_datagrams": 0, "repeated_sequences": 0,
                                      "identical_repeats": 0, "conflicting_sequences": 0})
        bucket = timeline[(int(stamp - meta["first_timestamp"]), service, direction)]
        bucket["packets"] += 1
        bucket["payload_bytes"] += len(data)
        frames = kcp_like_frames(data)
        if frames is None:
            stats["unparsed_datagrams"] += 1
            continue
        stats["compound_datagrams"] += len(frames) > 1
        for cmd, frg, sn, content in frames:
            stats["commands"][cmd] += 1
            if cmd not in (81, 88):
                continue
            if cmd == 81:
                stats["push_frames"] += 1
                stats["push_sizes"][len(content)] += 1
                stats["fragment_flags"][frg] += 1
                bucket["push_bytes"] += len(content)
            else:
                stats["cmd88_bytes"] += len(content)
                bucket["cmd88_bytes"] += len(content)
            inspect_bytes(content, findings, decompress=True)
            # 88 can reuse an 81 sequence with different content. Its body is
            # inspected separately, never silently substituted into an 81 run.
            if cmd == 88:
                continue
            group = push[(flow, data[:4])]
            if sn in group:
                stats["repeated_sequences"] += 1
                stats["identical_repeats"] += group[sn] == content
                stats["conflicting_sequences"] += group[sn] != content
            else:
                group[sn] = content
    reconstructed = []
    for (flow, _), parts in push.items():
        runs = sequence_runs(parts)
        for run in runs:
            inspect_bytes(run, findings, decompress=True)
        src, dst = flow[3:]
        reconstructed.append({"port": src if src in (4050, 10004) else dst,
                              "direction": "in" if src in (4050, 10004) else "out",
                              "data_commands": [81],
                              "unique_segments": len(parts), "contiguous_runs": len(runs),
                              "unique_payload_bytes": sum(map(len, parts.values())),
                              "aggregate_entropy": entropy(b"".join(parts.values()))})
    tcp_info = []
    for parts in tcp.values():
        runs = tcp_runs(parts)
        for run in runs:
            inspect_bytes(run, findings)
        info = tls_info(runs)
        info.update(contiguous_runs=len(runs), captured_unique_bytes=sum(map(len, runs)))
        tcp_info.append(info)
    meta["duration_seconds"] = round(meta.get("last_timestamp", 0) - meta.get("first_timestamp", 0), 3)
    return {"file": path.name, "sha256": hashlib.sha256(path.read_bytes()).hexdigest(),
            "metadata": dict(meta), "ports": dict(ports), "udp_kcp_like": udp,
            "sequence_reconstruction": reconstructed, "tcp_directions": tcp_info,
            "findings": findings,
            "timeline": [dict(second=s, port=p, direction=d, **v)
                         for (s, p, d), v in sorted(timeline.items())],
            "limitations": ["IPv4 only; skipped traffic is counted in metadata.",
                            "UDP layout is a hypothesis: 81/88 have declared body length; 86 occupies 24 bytes.",
                            "Concatenated sequence runs are not verified application messages.",
                            "88 bodies are probed individually; their sequence semantics are unknown.",
                            "No TLS/UDP decryption; no lz4/zstd/protobuf decoding.",
                            "No marker hit does not establish absence of leaderboard data.",
                            "Marker hits count probes, not distinct records or confirmed fields."]}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("captures", type=Path, nargs="+")
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    reports = [analyze(path) for path in args.captures]
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(reports, ensure_ascii=False, indent=2), encoding="utf-8")
    for report in reports:
        print(f"{report['file']}: {report['metadata']['duration_seconds']}s; "
              f"markers={dict(report['findings']['marker_hits'])}; "
              f"complete zlib/gzip probes={report['findings']['complete_compressed_streams']}")
    print(f"Metadata report saved: {args.output}")


if __name__ == "__main__":
    main()
