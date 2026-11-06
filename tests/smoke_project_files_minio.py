"""Opt-in real MinIO acceptance using a unique disposable project only.

Run with the application environment configured. Never pass a business project ID.
"""

import json
import uuid
from io import BytesIO

from fastapi.testclient import TestClient
from openpyxl import Workbook, load_workbook

from src import server


def workbook(pid=True, material='SS316L'):
    book = Workbook()
    sheet = book.active
    sheet.title = '清单'
    sheet.append(['Tag No. 位号', 'PID No. PID号', 'Material 材质'])
    sheet.append(['TEST-V001', 'PP26-0086-T-000001' if pid else None, material])
    stream = BytesIO()
    book.save(stream)
    return stream.getvalue()


def run():
    assert server._uses_minio_storage(), 'This smoke test requires MinIO'
    project = '__file_api_acceptance_' + uuid.uuid4().hex
    prefix = project + '/'
    minio = server._minio_client()
    assert not list(minio.list_objects(server.cfg.minio_bucket, prefix=prefix, recursive=True))
    client = TestClient(server.app)
    base = f'/api/projects/{project}/files'
    result = {'project_id': project}
    try:
        original = workbook()
        response = client.post(base, params={'prefix': 'Data Sheet/临时验收'}, files=[
            ('files', ('有PID.xlsx', original)), ('files', ('无PID.xlsx', workbook(False)))])
        assert response.status_code == 200, response.text
        assert response.json()['uploaded'] == 2, response.text
        params = {'prefix': 'Data Sheet/临时验收'}
        listed = client.get(base, params=params)
        assert listed.status_code == 200, listed.text
        rows = listed.json()['items']
        assert len(rows) == 2
        source = next(item for item in rows if item['name'] == '有PID.xlsx')
        assert client.get(base + '/download', params={'path': source['path']}).content == original
        conflict = client.post(base, params=params, files={'files': ('有PID.xlsx', b'wrong')})
        assert conflict.json()['results'][0]['status_code'] == 409
        renamed = client.patch(base, json={'path': source['path'], 'new_name': '修改后.xlsx', 'etag': source['etag']})
        assert renamed.status_code == 200, renamed.text
        destination = renamed.json()['path']
        replaced = client.put(base, params={'path': destination, 'etag': source['etag']},
                              files={'file': ('替换.xlsx', workbook(material='SS304'))})
        assert replaced.status_code == 200, replaced.text
        new_etag = replaced.json()['etag']
        assert client.delete(base, params={'path': destination, 'etag': source['etag']}).status_code == 409
        exported = client.post(f'/api/projects/{project}/json/export-from-storage', params={'source_prefix': params['prefix']})
        assert exported.status_code == 200, exported.text
        export = exported.json()
        assert export['success_files'] == 1, export
        assert export['missing_pid_files'] == 1, export
        assert export['equipment_count'] == 1, export
        downloaded = client.get(export['download_url'])
        assert downloaded.status_code == 200
        json.loads(downloaded.content)
        excel = client.get(export['equipment_list_download_url'])
        assert excel.status_code == 200
        sheet = load_workbook(BytesIO(excel.content)).active
        assert sheet['B4'].value == 'TEST-V001'
        assert sheet['I4'].value == 'PP26-0086-T-000001'
        assert sheet['E4'].value == 'SS304'
        deleted = client.delete(base, params={'path': destination, 'etag': new_etag})
        assert deleted.status_code == 200, deleted.text
        assert client.get(base + '/download', params={'path': destination}).status_code == 404
        assert client.get(export['download_url']).status_code == 200
        result.update(status='PASS', uploaded_files=2, success_files=1, missing_pid_files=1, equipment_rows=1,
                      actions=['upload', 'list', 'download', 'conflict', 'rename', 'replace', 'stale_etag',
                               'project_export', 'json_download', 'equipment_download', 'delete'])
    finally:
        keys = [item.object_name for item in minio.list_objects(server.cfg.minio_bucket, prefix=prefix, recursive=True)]
        for key in keys:
            assert key.startswith(prefix) and project.startswith('__file_api_acceptance_')
            minio.remove_object(server.cfg.minio_bucket, key)
        result['cleaned_test_objects'] = len(keys)
        result['cleanup_complete'] = not list(minio.list_objects(server.cfg.minio_bucket, prefix=prefix, recursive=True))
    print(json.dumps(result, ensure_ascii=False, indent=2))


if __name__ == '__main__':
    run()
