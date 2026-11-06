from src.source_deduplication import deduplicate_sources


def _source(tmp_path, name, body):
    path = tmp_path / name
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(body)
    return {'source_file': name, 'path': path}


def test_hash_dedup_prefers_classified_directory_independent_of_input_order(tmp_path):
    a = _source(tmp_path, '00 收集的Excel/valve.xls', b'content')
    b = _source(tmp_path, '02 Filter-Cobetter/valve.xls', b'content')
    for sources in ([a, b], [b, a]):
        kept, duplicates, failed = deduplicate_sources(sources)
        assert len(kept) == len(duplicates) == 1
        assert kept[0]['source_file'] == b['source_file']
        assert duplicates[0]['duplicate_of'] == b['source_file']
        assert len(duplicates[0]['sha256']) == 64
        assert not failed
    assert a['path'].read_bytes() == b['path'].read_bytes() == b'content'


def test_same_name_same_size_different_contents_are_not_duplicates(tmp_path):
    sources = [_source(tmp_path, 'a/same.xls', b'abc'), _source(tmp_path, 'b/same.xls', b'abd')]
    kept, duplicates, failed = deduplicate_sources(sources)
    assert len(kept) == 2
    assert not duplicates and not failed


def test_different_names_same_content_and_explicit_authority(tmp_path):
    sources = [_source(tmp_path, 'a/one.xls', b'abc'), _source(tmp_path, 'approved/renamed.xls', b'abc')]
    kept, duplicates, _ = deduplicate_sources(sources, ['approved'])
    assert kept[0]['source_file'] == 'approved/renamed.xls'
    assert duplicates[0]['source_file'] == 'a/one.xls'


def test_unique_collection_file_not_discarded_and_no_cross_call_cache(tmp_path):
    sources = [_source(tmp_path, '00 收集的Excel/unique.xls', b'abc')]
    for _ in range(2):
        kept, duplicates, _ = deduplicate_sources(sources)
        assert len(kept) == 1 and not duplicates


def test_hash_failure_is_reported_without_name_size_fallback(tmp_path):
    source = {'source_file': 'gone.xls', 'path': tmp_path / 'gone.xls'}
    kept, duplicates, failed = deduplicate_sources([source])
    assert not kept and not duplicates
    assert failed[0]['stage'] == 'hash'
    assert failed[0]['status'] == 'failed'


def test_authority_prefix_matches_directory_boundary(tmp_path):
    sources = [_source(tmp_path, 'aa/f.xls', b'a'), _source(tmp_path, 'a-other/f.xls', b'a')]
    kept, _, _ = deduplicate_sources(sources, ['a'])
    assert kept[0]['source_file'] == 'a-other/f.xls'
