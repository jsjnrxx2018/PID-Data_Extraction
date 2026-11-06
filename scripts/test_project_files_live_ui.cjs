const { chromium } = require('playwright');
const assert = require('node:assert/strict');
const path = require('node:path');

(async () => {
  const browser = await chromium.launch({ channel: 'msedge', headless: true });
  const context = await browser.newContext({ viewport: { width: 1440, height: 1000 } });
  const page = await context.newPage();
  const project = '__file_ui_acceptance_' + Date.now();
  const root = 'http://10.28.31.56:5173';
  const base = `${root}/api/projects/${project}/files`;
  const errors = [];
  page.on('pageerror', error => errors.push(String(error)));
  try {
    await page.goto(root);
    await page.getByRole('button', { name: '项目级处理', exact: true }).click();
    await page.getByLabel('项目编号', { exact: true }).fill(project);
    const manager = page.getByRole('region', { name: '项目文件仓库' });
    await manager.getByText('当前目录为空', { exact: true }).waitFor();
    await manager.locator('input[type=file]').setInputFiles({ name: '验收.txt', mimeType: 'text/plain', buffer: Buffer.from('original') });
    await manager.getByRole('button', { name: '重命名 验收.txt', exact: true }).click();
    await page.getByRole('dialog').getByLabel('名称', { exact: true }).fill('验收改名.txt');
    await page.getByRole('dialog').getByRole('button', { name: '保存', exact: true }).click();
    await manager.getByRole('button', { name: '替换 验收改名.txt', exact: true }).click();
    await page.getByRole('dialog').getByLabel('替换文件', { exact: true }).setInputFiles({ name: 'replacement.txt', mimeType: 'text/plain', buffer: Buffer.from('updated') });
    await page.getByRole('dialog').getByRole('button', { name: '确认替换' }).click();
    await page.getByRole('dialog').waitFor({ state: 'hidden' });
    const [download] = await Promise.all([
      page.waitForEvent('download'),
      manager.getByRole('link', { name: '下载 验收改名.txt', exact: true }).click(),
    ]);
    assert.equal(download.suggestedFilename(), '验收改名.txt');
    const response = await context.request.get(`${base}/download`, { params: { path: '验收改名.txt' } });
    assert.equal(response.status(), 200);
    assert.equal(await response.text(), 'updated');
    await manager.getByRole('button', { name: '删除 验收改名.txt', exact: true }).click();
    await page.getByRole('dialog').getByRole('button', { name: '确认删除' }).click();
    await manager.getByText('当前目录为空', { exact: true }).waitFor();
    await page.getByLabel('项目编号', { exact: true }).fill('test_data_cleared');
    await manager.getByRole('button', { name: '进入 test_data_cleared', exact: true }).click();
    await manager.getByRole('link', { name: '下载 PP24-0372-T-000262_Pressure Control Valve.xls', exact: true }).waitFor();
    await manager.scrollIntoViewIfNeeded();
    await page.screenshot({ path: path.resolve('outputs/minio-files-live-desktop.png') });
    await page.getByLabel('项目编号', { exact: true }).fill('工艺');
    await manager.getByRole('button', { name: '进入 工艺', exact: true }).click();
    await manager.getByRole('button', { name: '进入 Data Sheet', exact: true }).waitFor();
    await manager.getByRole('button', { name: '进入 Data Sheet', exact: true }).click();
    assert.equal(await manager.getByRole('button', { name: '返回上一级文件夹', exact: true }).isEnabled(), true);
    await manager.getByRole('button', { name: '返回上一级文件夹', exact: true }).click();
    assert.equal(await manager.getByRole('button', { name: '返回上一级文件夹', exact: true }).isEnabled(), false);
    assert.ok(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth));
    assert.deepEqual(errors, []);
    console.log(JSON.stringify({ status: 'PASS', project, realMinioViaWeb: true, download: download.suggestedFilename(), browserErrors: errors }));
  } finally {
    // Only remove objects created under this run's disposable project.
    const listing = await context.request.get(base);
    if (listing.ok()) {
      for (const item of (await listing.json()).items) {
        assert.ok(['验收.txt', '验收改名.txt'].includes(item.path));
        await context.request.delete(base, { params: { path: item.path, etag: item.etag } });
      }
    }
    await browser.close();
  }
})().catch(error => { console.error(error); process.exit(1); });
