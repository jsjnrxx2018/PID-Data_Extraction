const { chromium } = require('playwright');
const assert = require('node:assert/strict');
const path = require('node:path');

(async () => {
  const browser = await chromium.launch({ channel: 'msedge', headless: true });
  const page = await browser.newPage({ viewport: { width: 1440, height: 1050 } });
  const errors = [];
  page.on('pageerror', error => errors.push(String(error)));
  const objects = new Map([
    ['Data Sheet', { name: 'Data Sheet', path: 'Data Sheet', is_dir: true, size: 0 }],
    ['Data Sheet/测试阀门.xls', { name: '测试阀门.xls', path: 'Data Sheet/测试阀门.xls', is_dir: false, size: 512, etag: 'v1' }],
    ['Data Sheet/Pressure Control Valve 压力控制阀.xls', { name: 'Pressure Control Valve 压力控制阀.xls', path: 'Data Sheet/Pressure Control Valve 压力控制阀.xls', is_dir: false, size: 100000, etag: 'v1' }],
  ]);
  const mutations = [];
  await page.route('**/api/storage/projects', async route => route.fulfill({
    json: { items: [{ name: 'Data Sheet', path: 'Data Sheet', is_dir: true, size: 0 }], bucket: 'pid-projects', storage_backend: 'minio' },
  }));
  await page.route('**/api/projects/**/files**', async route => {
    const request = route.request(), url = new URL(request.url()), method = request.method();
    const prefix = url.searchParams.get('prefix') || '';
    if (method === 'GET') {
      const search = url.searchParams.get('search') || '';
      const items = [...objects.values()].filter(item => (item.path.includes('/') ? item.path.slice(0, item.path.lastIndexOf('/')) : '') === prefix && item.name.includes(search));
      return route.fulfill({ json: { items, next_cursor: null, storage_backend: 'minio' } });
    }
    mutations.push(method);
    if (method === 'PATCH') {
      const body = request.postDataJSON(), item = objects.get(body.path);
      assert.ok(item);
      objects.delete(body.path);
      const key = prefix + body.path.slice(0, body.path.lastIndexOf('/') + 1) + body.new_name;
      objects.set(key, { ...item, name: body.new_name, path: key });
    } else if (method === 'DELETE') objects.delete(url.searchParams.get('path'));
    else if (method === 'PUT') {
      const item = objects.get(url.searchParams.get('path'));
      objects.set(item.path, { ...item, etag: 'v2' });
    } else if (method === 'POST' && url.pathname.endsWith('/folders')) {
      const body = request.postDataJSON();
      objects.set(body.path, { name: body.path.split('/').pop(), path: body.path, is_dir: true, size: 0 });
    } else if (method === 'POST') {
      const key = prefix ? prefix + '/upload.xls' : 'upload.xls';
      objects.set(key, { name: 'upload.xls', path: key, is_dir: false, size: 10, etag: 'v1' });
      return route.fulfill({ json: { uploaded: 1, failed: 0, results: [{ name: 'upload.xls', success: true }] } });
    }
    return route.fulfill({ json: {} });
  });
  await page.goto('http://127.0.0.1:5174/');
  await page.getByRole('button', { name: '项目级处理', exact: true }).click();
  const manager = page.getByRole('region', { name: '项目文件仓库' });
  await manager.getByRole('button', { name: '进入 Data Sheet', exact: true }).waitFor();
  assert.equal(await manager.getByRole('button', { name: 'pid-projects 根目录', exact: true }).isEnabled(), false);
  await manager.getByRole('button', { name: '进入 Data Sheet', exact: true }).click();
  assert.equal(await manager.getByRole('button', { name: '返回上一级文件夹', exact: true }).isEnabled(), true);
  await manager.getByRole('button', { name: '返回上一级文件夹', exact: true }).click();
  assert.equal(await manager.getByRole('button', { name: '返回上一级文件夹', exact: true }).isEnabled(), false);
  await manager.getByRole('button', { name: '进入 Data Sheet', exact: true }).click();
  await manager.getByRole('button', { name: '以此目录扫描' }).click();
  assert.equal(await page.getByLabel('MinIO 路径', { exact: true }).inputValue(), 'Data Sheet');
  await manager.getByRole('button', { name: '重命名 测试阀门.xls', exact: true }).click();
  await page.getByRole('dialog').getByLabel('名称', { exact: true }).fill('改名阀门.xls');
  await page.getByRole('dialog').getByRole('button', { name: '保存', exact: true }).click();
  await manager.getByRole('button', { name: '替换 改名阀门.xls', exact: true }).click();
  await page.getByRole('dialog').getByLabel('替换文件', { exact: true }).setInputFiles({ name: 'source.xls', mimeType: 'application/vnd.ms-excel', buffer: Buffer.from('test') });
  await page.getByRole('dialog').getByRole('button', { name: '确认替换' }).click();
  await manager.getByRole('button', { name: '删除 改名阀门.xls', exact: true }).click();
  await page.getByRole('dialog').getByRole('button', { name: '取消', exact: true }).click();
  assert.ok(objects.has('Data Sheet/改名阀门.xls'));
  await manager.getByRole('button', { name: '删除 改名阀门.xls', exact: true }).click();
  await page.getByRole('dialog').getByRole('button', { name: '确认删除' }).click();
  await page.getByRole('dialog').waitFor({ state: 'hidden' });
  assert.ok(!objects.has('Data Sheet/改名阀门.xls'));
  await manager.locator('input[type=file]').setInputFiles({ name: 'upload.xls', mimeType: 'application/vnd.ms-excel', buffer: Buffer.from('test') });
  await manager.getByText('上传成功 1 个，失败 0 个').waitFor();
  await manager.getByRole('button', { name: '新建文件夹', exact: true }).click();
  await page.getByRole('dialog').getByLabel('名称', { exact: true }).fill('新增目录');
  await page.getByRole('dialog').getByRole('button', { name: '保存', exact: true }).click();
  await manager.getByRole('button', { name: '进入 新增目录', exact: true }).waitFor();
  await manager.getByRole('textbox', { name: '搜索当前目录及子目录' }).fill('upload');
  await manager.getByRole('button', { name: '删除 upload.xls', exact: true }).waitFor();
  await page.waitForFunction(() => document.querySelectorAll('.project-files tbody tr').length === 1);
  await manager.getByRole('textbox', { name: '搜索当前目录及子目录' }).fill('');
  await manager.getByRole('button', { name: '进入 新增目录', exact: true }).waitFor();
  await page.screenshot({ path: path.resolve('outputs/minio-files-desktop.png'), fullPage: true });
  await manager.scrollIntoViewIfNeeded();
  assert.ok(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth), 'Page overflows horizontally');
  await manager.getByRole('button', { name: '删除 upload.xls', exact: true }).click();
  await page.screenshot({ path: path.resolve('outputs/minio-files-desktop-dialog.png') });
  await page.keyboard.press('Escape');
  assert.deepEqual(errors, []);
  assert.ok(['POST', 'PATCH', 'PUT', 'DELETE'].every(method => mutations.includes(method)));
  console.log(JSON.stringify({ result: 'PASS', browserErrors: errors, mutations, desktop: '1440x1050' }));
  await browser.close();
})().catch(error => { console.error(error); process.exit(1); });
