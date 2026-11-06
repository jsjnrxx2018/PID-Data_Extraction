const { chromium } = require('playwright');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');

const labels = {
  projectMode: '\u9879\u76ee\u7ea7\u5904\u7406',
  manager: '\u9879\u76ee\u6587\u4ef6\u4ed3\u5e93',
  search: '\u641c\u7d22\u5f53\u524d\u76ee\u5f55\u53ca\u5b50\u76ee\u5f55',
  enterProject: '\u8fdb\u5165\u9879\u76ee test_data_cleared',
  enterOtherProject: '\u8fdb\u5165\u9879\u76ee \u5de5\u827a',
  chinese: '\u9600\u95e8',
};

(async () => {
  const browser = await chromium.launch({ channel: 'msedge', headless: true });
  try {
    const page = await browser.newPage({ viewport: { width: 1440, height: 1000 } });
    const errors = [];
    page.on('pageerror', error => errors.push(String(error)));
    const projects = ['test_data_cleared', '\u5de5\u827a', '\u5197\u4f59\u8fc7\u6ee4Data sheet'];
    const requests = [];
    await page.route('**/api/storage/projects', async route => {
      await new Promise(resolve => setTimeout(resolve, 600));
      await route.fulfill({ json: {
        items: projects.map(name => ({ name, path: name, is_dir: true, size: 0 })),
        bucket: 'pid-projects', storage_backend: 'minio',
      } });
    });
    await page.route('**/api/projects/**/files?**', async route => {
      const url = new URL(route.request().url());
      const query = url.searchParams.get('search') || '';
      requests.push(query);
      // An older query finishes last to exercise cancellation and response guards.
      await new Promise(resolve => setTimeout(resolve, query === 'stale' ? 1500 : 600));
      await route.fulfill({ json: {
        items: ['valve.xlsx', 'other.xls', `${labels.chinese}.xls`]
          .filter(name => name.includes(query))
          .map(name => ({ name, path: name, is_dir: false, size: 512, etag: 'v1', modified: null })),
        next_cursor: null, storage_backend: 'minio',
      } });
    });
    await page.goto(process.env.TEST_BASE_URL || 'http://127.0.0.1:5173/');
    await page.getByRole('button', { name: labels.projectMode, exact: true }).click();
    const manager = page.getByRole('region', { name: labels.manager });
    const search = manager.getByRole('textbox', { name: labels.search });
    await manager.locator('tbody tr').nth(2).waitFor();

    const typeWithoutRefocusing = async value => {
      await search.click();
      for (const character of value) {
        await page.keyboard.type(character);
        await page.waitForTimeout(50);
        assert.ok(await search.isEnabled(), 'Search must remain enabled while listing loads');
        assert.ok(await search.evaluate(element => element === document.activeElement),
          'Search must retain focus after each character');
      }
      assert.equal(await search.inputValue(), value);
    };
    await typeWithoutRefocusing('test_data');
    await page.waitForTimeout(950);
    assert.equal(await search.inputValue(), 'test_data');
    await search.fill('');
    await manager.locator('tbody tr').nth(2).waitFor();
    await manager.getByRole('button', { name: labels.enterOtherProject, exact: true }).click();
    await manager.getByText('valve.xlsx', { exact: true }).waitFor({ timeout: 2500 });
    assert.equal(await manager.getByRole('button', { name: labels.enterOtherProject, exact: true }).count(), 0,
      'One click must leave the project root list');
    await manager.getByRole('button', { name: '返回 pid-projects', exact: true }).click();
    await manager.locator('tbody tr').nth(2).waitFor();
    await manager.getByRole('button', { name: labels.enterProject, exact: true }).click();
    await manager.locator('tbody tr').nth(2).waitFor();

    await typeWithoutRefocusing('valve');
    await page.waitForTimeout(950);
    assert.deepEqual(await manager.locator('tbody td:first-child').allTextContents(), ['valve.xlsx']);
    assert.ok(requests.includes('valve'), 'Final query must reach the file-list API');

    await search.fill('');
    await manager.locator('tbody tr').nth(2).waitFor();
    await search.click();
    await search.dispatchEvent('compositionstart', { data: '' });
    await page.keyboard.insertText(labels.chinese);
    await search.dispatchEvent('compositionupdate', { data: labels.chinese });
    await page.waitForTimeout(350);
    assert.ok(await search.isEnabled(), 'IME input must remain enabled while searching');
    assert.ok(await search.evaluate(element => element === document.activeElement), 'IME input must keep focus');
    await search.dispatchEvent('compositionend', { data: labels.chinese });
    await page.waitForTimeout(650);
    assert.equal(await search.inputValue(), labels.chinese);
    assert.deepEqual(await manager.locator('tbody td:first-child').allTextContents(), [`${labels.chinese}.xls`]);

    await search.fill('stale');
    await page.waitForTimeout(350);
    await search.fill('valve');
    await page.waitForTimeout(1800);
    assert.deepEqual(await manager.locator('tbody td:first-child').allTextContents(), ['valve.xlsx'],
      'A delayed old query must not overwrite the newest results');
    assert.ok(await search.evaluate(element => element === document.activeElement));

    await manager.scrollIntoViewIfNeeded();
    const artifactDir = path.resolve('outputs');
    fs.mkdirSync(artifactDir, { recursive: true });
    await page.screenshot({ path: path.join(artifactDir, 'project-files-search-fixed.png') });
    assert.deepEqual(errors, []);
    console.log(JSON.stringify({ result: 'PASS', continuousTyping: true, rootSearchFocus: true,
      projectSearch: true, simulatedComposition: true, staleResponseIgnored: true, browserErrors: errors }));
  } finally {
    await browser.close();
  }
})().catch(error => { console.error(error); process.exitCode = 1; });
