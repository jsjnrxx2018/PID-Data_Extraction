"""File CRUD contract is identical for local and MinIO backends."""

from datetime import datetime, timezone
from hashlib import sha256
from io import BytesIO
from types import SimpleNamespace

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from src import project_files


class FakeMinio:
    def __init__(self):
        self.objects = {}
        self.responses = []
        self.fail_copy = False

    def put_object(self, bucket, key, stream, length, **kwargs):
        self.objects[key] = stream.read(length)

    def stat_object(self, bucket, key):
        if key not in self.objects:
            raise FileNotFoundError(key)
        return SimpleNamespace(size=len(self.objects[key]), etag=sha256(self.objects[key]).hexdigest(),
                               last_modified=datetime.now(timezone.utc))

    def list_objects(self, bucket, prefix, recursive=False, start_after=None):
        if recursive:
            for name in sorted(self.objects):
                if not name.startswith(prefix) or (start_after and name <= start_after):
                    continue
                info = self.stat_object(bucket, name)
                info.object_name, info.is_dir = name, name.endswith('/')
                yield info
            return
        entries = {}
        for key in self.objects:
            if not key.startswith(prefix):
                continue
            tail = key[len(prefix):]
            name = prefix + tail.split('/')[0] + '/' if '/' in tail else key
            if not tail or (start_after and name <= start_after):
                continue
            directory = name.endswith('/')
            info = SimpleNamespace(size=0, etag=None, last_modified=None) if directory else self.stat_object(bucket, name)
            info.object_name, info.is_dir = name, directory
            entries[name] = info
        yield from (entries[name] for name in sorted(entries))

    def get_object(self, bucket, key):
        self.stat_object(bucket, key)

        class Response(BytesIO):
            released = False

            def release_conn(self):
                self.released = True

        response = Response(self.objects[key])
        self.responses.append(response)
        return response

    def remove_object(self, bucket, key):
        del self.objects[key]

    def copy_object(self, bucket, destination, source):
        if self.fail_copy:
            raise RuntimeError('copy failed')
        self.objects[destination] = self.objects[source.object_name]


@pytest.fixture(params=['local', 'minio'])
def client(request, tmp_path):
    fake = FakeMinio()
    app = FastAPI()
    app.include_router(project_files.project_files_router(backend=lambda: request.param, root=lambda: tmp_path,
                       client=lambda: fake, bucket=lambda: 'pid-projects'))
    with TestClient(app) as client:
        client.fake_minio = fake
        client.storage_root = tmp_path
        client.backend_name = request.param
        yield client


BASE = '/api/projects/工艺/files'


def upload(client, name='阀门.xls', body=b'excel', prefix=''):
    return client.post(BASE, params={'prefix': prefix}, files=[('files', (name, body))])


def entry(client, prefix=''):
    return next(item for item in client.get(BASE, params={'prefix': prefix}).json()['items'] if not item['is_dir'])


def test_upload_browse_download_and_project_isolation(client):
    response = client.post(BASE, params={'prefix': 'Data Sheet/阀门'}, files=[
        ('files', ('一号.xls', b'one')), ('files', ('二号.xlsx', b'two'))])
    assert response.status_code == 200
    assert response.json()['uploaded'] == 2
    root = client.get(BASE).json()['items']
    assert [(x['name'], x['is_dir']) for x in root] == [('Data Sheet', True)]
    rows = client.get(BASE, params={'prefix': 'Data Sheet/阀门'}).json()['items']
    assert len(rows) == 2
    for row in rows:
        downloaded = client.get(BASE + '/download', params={'path': row['path']})
        assert downloaded.status_code == 200
        assert downloaded.content in (b'one', b'two')
        assert 'attachment' in downloaded.headers['content-disposition']
        assert downloaded.headers['x-content-type-options'] == 'nosniff'
    assert client.get('/api/projects/other/files').json()['items'] == []
    assert client.get('/api/projects/other/files/download', params={'path': rows[0]['path']}).status_code == 404
    if client.backend_name == 'minio':
        assert all(r.closed and r.released for r in client.fake_minio.responses)


def test_conflict_partial_result_and_replace(client):
    upload(client)
    response = client.post(BASE, files=[('files', ('阀门.xls', b'overwrite')), ('files', ('new.xls', b'new'))])
    assert response.json()['uploaded'] == 1
    assert response.json()['failed'] == 1
    assert response.json()['results'][0]['status_code'] == 409
    row = next(x for x in client.get(BASE).json()['items'] if x['name'] == '阀门.xls')
    params = {'path': row['path'], 'etag': row['etag']}
    assert client.get(BASE + '/download', params={'path': row['path']}).content == b'excel'
    assert client.put(BASE, params=params, files={'file': ('valve.txt', b'bad')}).status_code == 400
    assert client.put(BASE, params=params, files={'file': ('valve.xls', b'updated')}).status_code == 200
    assert client.get(BASE + '/download', params={'path': row['path']}).content == b'updated'
    assert client.put(BASE, params=params, files={'file': ('valve.xls', b'stale')}).status_code == 409
    assert client.delete(BASE, params=params).status_code == 409


def test_rename_delete_and_stale_version(client):
    upload(client, prefix='设备')
    row = entry(client, '设备')
    request = {'path': row['path'], 'new_name': '改名.xls', 'etag': row['etag']}
    assert client.patch(BASE, json={**request, 'etag': 'stale'}).status_code == 409
    assert client.patch(BASE, json=request).status_code == 200
    assert client.get(BASE + '/download', params={'path': row['path']}).status_code == 404
    renamed = entry(client, '设备')
    assert renamed['path'] == '设备/改名.xls'
    params = {'path': renamed['path'], 'etag': renamed['etag']}
    assert client.delete(BASE, params=params).status_code == 200
    assert client.get(BASE + '/download', params={'path': renamed['path']}).status_code == 404
    assert client.delete(BASE, params=params).status_code == 404


def test_rename_does_not_overwrite(client):
    upload(client, 'a.xls', b'a')
    upload(client, 'b.xls', b'b')
    row = entry(client)
    assert client.patch(BASE, json={'path': 'a.xls', 'new_name': 'b.xls', 'etag': row['etag']}).status_code == 409
    assert client.get(BASE + '/download', params={'path': 'a.xls'}).content == b'a'
    assert client.get(BASE + '/download', params={'path': 'b.xls'}).content == b'b'


def test_pagination_search_and_folder(client):
    assert client.post(BASE + '/folders', json={'path': '空目录/子目录'}).status_code == 200
    assert client.get(BASE, params={'prefix': '空目录'}).json()['items'][0]['name'] == '子目录'
    for name in ['a.xls', 'b.xls', 'c.pdf']:
        upload(client, name)
    first = client.get(BASE, params={'limit': 2}).json()
    second = client.get(BASE, params={'limit': 2, 'cursor': first['next_cursor']}).json()
    assert len(first['items'] + second['items']) == 4
    assert len({x['path'] for x in first['items'] + second['items']}) == 4
    assert second['next_cursor'] is None
    assert len(client.get(BASE, params={'search': '.XLS'}).json()['items']) == 2


def test_search_recursively_uses_current_directory_as_root(client):
    upload(client, 'root.xls', prefix='根目录')
    upload(client, 'nested.xls', prefix='根目录/子目录')
    upload(client, 'outside.xls', prefix='其他目录')

    response = client.get(BASE, params={'prefix': '根目录', 'search': '.XLS'})

    assert response.status_code == 200
    assert [(item['path'], item['is_dir']) for item in response.json()['items']] == [
        ('根目录/root.xls', False),
        ('根目录/子目录/nested.xls', False),
    ]


@pytest.mark.parametrize('path', ['../other/a.xls', '/other/a.xls', 'a/../../b', 'a\\b', 'C:/a', 'a//b', 'a/./b', 'a\x00b', ''])
def test_reject_unsafe_paths(client, path):
    assert client.get(BASE + '/download', params={'path': path}).status_code == 400
    assert client.delete(BASE, params={'path': path, 'etag': 'x'}).status_code == 400
    assert client.put(BASE, params={'path': path, 'etag': 'x'}, files={'file': ('a.xls', b'x')}).status_code == 400
    assert client.post(BASE + '/folders', json={'path': path}).status_code == 400


def test_invalid_upload_limits_and_missing(client, monkeypatch):
    assert client.post(BASE).status_code == 400
    assert upload(client, '../a.xls').json()['results'][0]['status_code'] == 400
    assert client.get(BASE + '/download', params={'path': 'missing.xls'}).status_code == 404
    assert client.delete(BASE, params={'path': 'folder', 'etag': 'x'}).status_code == 404
    monkeypatch.setattr(project_files, 'MAX_FILE_BYTES', 4)
    assert upload(client, body=b'12345').json()['results'][0]['status_code'] == 413
    assert client.get(BASE).json()['items'] == []


def test_copy_failure_preserves_source(client):
    if client.backend_name != 'minio':
        return
    upload(client)
    client.fake_minio.fail_copy = True
    row = entry(client)
    response = client.patch(BASE, json={'path': row['path'], 'new_name': 'new.xls', 'etag': row['etag']})
    assert response.status_code == 503
    assert client.get(BASE + '/download', params={'path': row['path']}).content == b'excel'


def test_minio_inch_quotes_in_existing_excel_names(client):
    if client.backend_name != 'minio':
        return
    filename = 'PP24-0372-T-000285_气动_1"_A4LE.xls'
    # Existing objects use literal inch quotes; HTTP multipart clients may encode them.
    client.fake_minio.objects['工艺/' + filename] = b'excel'
    row = entry(client)
    assert row['name'] == filename
    downloaded = client.get(BASE + '/download', params={'path': filename})
    assert downloaded.status_code == 200
    assert downloaded.content == b'excel'
    assert '%22' in downloaded.headers['content-disposition']
    assert client.delete(BASE, params={'path': filename, 'etag': row['etag']}).status_code == 200


def test_local_symlink_cannot_cross_projects(client):
    if client.backend_name != 'local':
        return
    outside = client.storage_root / 'other'
    outside.mkdir()
    (outside / 'secret.xls').write_bytes(b'secret')
    project = client.storage_root / '工艺'
    project.mkdir()
    try:
        (project / 'link').symlink_to(outside, target_is_directory=True)
    except OSError:
        pytest.skip('Symlink creation not permitted on this platform')
    assert client.get(BASE + '/download', params={'path': 'link/secret.xls'}).status_code == 400
    assert client.get(BASE).json()['items'] == []
