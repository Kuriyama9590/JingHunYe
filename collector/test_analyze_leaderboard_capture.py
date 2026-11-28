import collections
import struct
import unittest
import zlib

from analyze_leaderboard_capture import (
    inspect_bytes, kcp_like_frames, sequence_runs, tcp_runs, tls_info,
)


def frame(cmd, sn, body=b"", last_word=None):
    return struct.pack("<IBBHIIII", 123, cmd, 0, 32, 0, sn, 0,
                       len(body) if last_word is None else last_word) + body


class CaptureAnalysisTests(unittest.TestCase):
    def test_compound_datagram_with_ack_word_that_is_not_a_length(self):
        data = frame(86, 10, last_word=256) + frame(81, 11, b"payload")
        self.assertEqual(kcp_like_frames(data), [(86, 0, 10, b""), (81, 0, 11, b"payload")])

    def test_damaged_tail_rejects_whole_datagram(self):
        self.assertIsNone(kcp_like_frames(frame(81, 1, b"abc") + b"broken"))
        self.assertIsNone(kcp_like_frames(frame(81, 1, b"abc", last_word=99)))

    def test_unknown_commands_are_not_treated_as_standard_kcp(self):
        self.assertIsNone(kcp_like_frames(frame(82, 1)))

    def test_tcp_overlap_reordering_gap_and_wrap(self):
        self.assertEqual(tcp_runs([(102, b"cdef"), (100, b"abcd"), (110, b"xy")]),
                         [b"abcdef", b"xy"])
        self.assertEqual(tcp_runs([(0xfffffffe, b"ab"), (0, b"cd")]), [b"abcd"])

    def test_sequence_gaps_do_not_join_unrelated_bytes(self):
        parts = {0xfffffffe: b"a", 0xffffffff: b"b", 0: b"c", 2: b"d"}
        self.assertEqual(sequence_runs(parts), [b"abc", b"d"])

    def test_complete_compressed_data_and_truncated_data(self):
        clear = b'{"leaderboard":[{"rank":1}]}'
        findings = {"marker_hits": collections.Counter(), "complete_compressed_streams": 0}
        inspect_bytes(b"prefix" + zlib.compress(clear), findings, decompress=True)
        self.assertEqual(findings["complete_compressed_streams"], 1)
        self.assertEqual(findings["marker_hits"]["leaderboard"], 1)
        findings = {"marker_hits": collections.Counter(), "complete_compressed_streams": 0}
        inspect_bytes(zlib.compress(clear)[:-3], findings, decompress=True)
        self.assertEqual(findings["complete_compressed_streams"], 0)

    def test_tls_hello_split_between_records(self):
        name = b"example.com"
        entry = b"\x00" + len(name).to_bytes(2, "big") + name
        ext = len(entry).to_bytes(2, "big") + entry
        extensions = b"\x00\x00" + len(ext).to_bytes(2, "big") + ext
        body = b"\x03\x03" + bytes(32) + b"\x00\x00\x02\x13\x01\x01\x00"
        body += len(extensions).to_bytes(2, "big") + extensions
        hello = b"\x01" + len(body).to_bytes(3, "big") + body
        def record(kind, data):
            return bytes([kind]) + b"\x03\x03" + len(data).to_bytes(2, "big") + data
        info = tls_info([record(22, hello[:20]) + record(22, hello[20:]) + record(23, b"encrypted")])
        self.assertEqual(info["sni_domains"], ["example.com"])
        self.assertEqual(info["application_record_bytes"], 9)


if __name__ == "__main__":
    unittest.main()
