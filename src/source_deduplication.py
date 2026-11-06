"""Select one authoritative source per content hash, without deleting inputs."""
import hashlib
import re
from pathlib import Path, PurePosixPath


def _parts(name):
    return PurePosixPath(str(name).replace('\\', '/')).parts


def _priority(source, preferred_prefixes):
    name = str(source['source_file']).replace('\\', '/')
    parts = _parts(name)
    rank = len(preferred_prefixes)
    for index, prefix in enumerate(preferred_prefixes):
        prefix_parts = _parts(str(prefix).strip('/'))
        if prefix_parts and parts[:len(prefix_parts)] == prefix_parts:
            rank = index
            break
    collected = any(re.sub(r'\s+', '', part).casefold() in {'00收集的excel', '收集的excel'} for part in parts[:-1])
    return rank, collected, len(parts), name.casefold(), name, str(source['path'])


def deduplicate_sources(sources, preferred_prefixes=()):
    """Hash before parsing. Unreadable inputs are failures, never weak-key matches."""
    groups = {}
    failed = []
    for source in sources:
        digest = hashlib.sha256()
        size = 0
        try:
            with Path(source['path']).open('rb') as stream:
                for block in iter(lambda: stream.read(1024 * 1024), b''):
                    size += len(block)
                    digest.update(block)
        except OSError as error:
            failed.append({'source_file': source['source_file'], 'raw_ref': source.get('raw_ref'),
                           'status': 'failed', 'stage': 'hash', 'error': str(error), 'equipment_count': 0})
            continue
        item = dict(source, sha256=digest.hexdigest(), size_bytes=size)
        groups.setdefault(item['sha256'], []).append(item)

    kept, duplicates = [], []
    for group in groups.values():
        ordered = sorted(group, key=lambda item: _priority(item, preferred_prefixes))
        authority = ordered[0]
        kept.append(authority)
        for item in ordered[1:]:
            duplicates.append({'source_file': item['source_file'], 'raw_ref': item.get('raw_ref'),
                               'status': 'duplicate', 'reason': 'SHA-256 相同，跳过重复文件',
                               'duplicate_of': authority['source_file'], 'sha256': item['sha256'],
                               'size_bytes': item['size_bytes'], 'equipment_count': 0})
    return (sorted(kept, key=lambda item: str(item['source_file'])),
            sorted(duplicates, key=lambda item: str(item['source_file'])), failed)
