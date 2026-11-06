from types import SimpleNamespace

from fastapi.testclient import TestClient

from src import server


class FakeProjectMinio:
    def list_objects(self, bucket, prefix='', recursive=False):
        assert bucket == 'pid-projects'
        assert prefix == ''
        assert recursive is False
        yield SimpleNamespace(object_name='工艺/', is_dir=True)
        yield SimpleNamespace(object_name='test_data_cleared/', is_dir=True)
        yield SimpleNamespace(object_name='root-file.txt', is_dir=False)


def test_storage_root_lists_projects_only(monkeypatch):
    monkeypatch.setattr(server.cfg, 'storage_backend', 'minio')
    monkeypatch.setattr(server, '_minio_client', lambda: FakeProjectMinio())
    response = TestClient(server.app).get('/api/storage/projects')
    assert response.status_code == 200
    payload = response.json()
    assert payload['bucket'] == 'pid-projects'
    assert [item['name'] for item in payload['items']] == ['test_data_cleared', '工艺']
    assert all(item['is_dir'] for item in payload['items'])
