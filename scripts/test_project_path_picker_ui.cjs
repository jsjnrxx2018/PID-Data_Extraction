const { chromium } = require('playwright');
const assert = require('node:assert/strict');

(async () => {
  const browser = await chromium.launch({ channel: 'msedge', headless: true });
  try {
    const page = await browser.newPage({ viewport: { width: 1440, height: 1000 } });
    const requests = [];
    await page.route('**/api/storage/projects', route => route.fulfill({ json: {
      items: [{ name: 'test_data_cleared', path: 'test_data_cleared', is_dir: true, size: 0 }],
      bucket: 'pid-projects', storage_backend: 'minio',
    } }));
    await page.route('**/api/projects/**/files**', async route => {
      const url = new URL(route.request().url());
      const prefix = url.searchParams.get('prefix') || '';
      requests.push(prefix);
      const folders = {
        '': ['Data Sheet', '工艺'],
        'Data Sheet': ['19 Y Strainer', '20 Pump'],
        'Data Sheet/19 Y Strainer': [],
      };
      await route.fulfill({ json: {
        items: (folders[prefix] || []).map(name => ({
          name, path: prefix ? `${prefix}/${name}` : name, is_dir: true, size: 0, etag: null, modified: null,
        })),
        next_cursor: null, storage_backend: 'minio',
      } });
    });
    await page.goto(process.env.TEST_BASE_URL || 'http://127.0.0.1:5173/');
    await page.getByRole('button', { name: '项目级处理', exact: true }).click();
    const picker = page.getByRole('dialog', { name: '选择 MinIO 路径' });
    const pathInput = page.getByRole('textbox', { name: 'MinIO 路径' });
    await pathInput.click();
    await picker.waitFor();
    await picker.getByRole('button', { name: 'Data Sheet', exact: true }).click();
    assert.equal(await pathInput.inputValue(), 'Data Sheet');
    await picker.getByRole('button', { name: '19 Y Strainer', exact: true }).click();
    assert.equal(await pathInput.inputValue(), 'Data Sheet/19 Y Strainer');
    await picker.getByRole('button', { name: '上一级', exact: true }).click();
    assert.equal(await pathInput.inputValue(), 'Data Sheet');
    await picker.getByRole('button', { name: /选择此目录/ }).click();
    await picker.waitFor({ state: 'hidden' });
    assert.ok(requests.includes('') && requests.includes('Data Sheet'));
    console.log(JSON.stringify({ result: 'PASS', nestedPath: await pathInput.inputValue(), requests }));
  } finally {
    await browser.close();
  }
})().catch(error => { console.error(error); process.exitCode = 1; });
