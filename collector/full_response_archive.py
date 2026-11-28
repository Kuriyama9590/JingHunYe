# -*- coding: utf-8 -*-
"""Lossless JSON-compatible public battle payload archive; Python 2/3 compatible."""
import base64
import hashlib
import json
import os
import time

try:
    _text_type = unicode
    _binary_type = str
    _integer_types = (int, long)
except NameError:
    _text_type = str
    _binary_type = bytes
    _integer_types = (int,)


def full_response_plain(value):
    if value is None or isinstance(value, (bool, float, _text_type) + _integer_types):
        return value
    if isinstance(value, _binary_type):
        try:
            return value.decode('utf-8')
        except UnicodeDecodeError:
            return {'__raw_bytes_base64__': base64.b64encode(value).decode('ascii')}
    if isinstance(value, (list, tuple)):
        return [full_response_plain(item) for item in value]
    if hasattr(value, 'items'):
        result = {}
        for key, item in value.items():
            key = full_response_plain(key)
            if not isinstance(key, _text_type):
                if key is None or isinstance(key, (bool, float) + _integer_types):
                    key = _text_type(key)
                else:
                    raise TypeError('Unsupported public response mapping key')
            if key in result:
                raise ValueError('Public response keys collide after JSON conversion')
            result[key] = full_response_plain(item)
        return result
    raise TypeError('Unsupported public response value: ' + type(value).__name__)


class FullResponseArchive(object):
    def __init__(self, path, run_id):
        self.path, self.run_id, self.count = path, run_id, 0
        # A retry must resume the existing collector; never overwrite prior raw data.
        handle = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        os.close(handle)

    def append(self, battle_id, battle):
        if battle.get('battle_id') != battle_id:
            raise ValueError('Public response battle identity mismatch')
        record = {'run_id': self.run_id, 'battle_id': battle_id, 'captured_at': time.time(),
                  'battle': full_response_plain(battle)}
        line = (json.dumps(record, ensure_ascii=True, separators=(',', ':')) + '\n').encode('ascii')
        with open(self.path, 'ab') as stream:
            stream.write(line)
            stream.flush()
            os.fsync(stream.fileno())
        self.count += 1
        return {'record_index': self.count, 'line_sha256': hashlib.sha256(line).hexdigest()}


def iter_full_responses(path, run_id):
    with open(path, 'rb') as stream:
        for index, line in enumerate(stream, 1):
            record = json.loads(line.decode('ascii'))
            if record.get('run_id') != run_id or record.get('battle_id') != record['battle'].get('battle_id'):
                raise ValueError('Mixed run or battle identity in full-response archive')
            yield index, hashlib.sha256(line).hexdigest(), record
