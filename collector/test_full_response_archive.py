import base64
import copy
import hashlib
import json
import tempfile
import unittest
from pathlib import Path

from full_response_archive import FullResponseArchive, full_response_plain, iter_full_responses


class FullResponseArchiveTests(unittest.TestCase):
    def test_all_nested_performance_fields_and_absence_are_preserved(self):
        battle = {'battle_id': 'b1', 'duration': 429, 'player_info': {'p1': {
            'damage': 0, 'rescue': 3, 'decipher': 127.5, 'mvp': False,
            'score': None, 'future_field': {'a': [1, 2, {'unknown_stat': 8}]}}}}
        original = copy.deepcopy(battle)
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / 'full.jsonl'
            archive = FullResponseArchive(str(path), 'run')
            index = archive.append('b1', battle)
            rows = list(iter_full_responses(path, 'run'))
            self.assertEqual(rows[0][2]['battle'], original)
            self.assertNotIn('rating', rows[0][2]['battle']['player_info']['p1'])
            self.assertEqual(index['line_sha256'], hashlib.sha256(path.read_bytes()).hexdigest())
            self.assertEqual(battle, original)
            with self.assertRaises(FileExistsError):
                FullResponseArchive(str(path), 'run')

    def test_binary_payload_is_reversible_and_unknown_objects_are_not_silently_dropped(self):
        payload = b'\xff\x00\xfe'
        encoded = full_response_plain(payload)
        self.assertEqual(base64.b64decode(encoded['__raw_bytes_base64__']), payload)
        with self.assertRaises(TypeError):
            full_response_plain(object())

    def test_mixed_run_or_battle_identity_is_rejected(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / 'full.jsonl'
            archive = FullResponseArchive(str(path), 'run')
            with self.assertRaises(ValueError):
                archive.append('b1', {'battle_id': 'b2'})
            archive.append('b1', {'battle_id': 'b1'})
            with self.assertRaises(ValueError):
                list(iter_full_responses(path, 'another_run'))


if __name__ == '__main__':
    unittest.main()
