import { test, expect } from '@playwright/test';
import { readFileSync } from 'node:fs';
import { join } from 'node:path';

/** The unlinked download history. The data is served here, so no test depends on GitHub. */
const DATA = '**/familiar/stats/stats.json';
const day = (date: string, n: number, docker: number | null = 8000 + n) =>
  ({ date, mac_versioned: n, mac_direct: n, model: n, docker, stars: 39, forks: 5 });
const releases = [{ tag: 'v9.9.9', published: '2026-12-01', mac_versioned: 4, mac_direct: 2, model: 1 }];
const serve = (days: unknown[]) => ({ json: { days, releases }, headers: { 'access-control-allow-origin': '*' } });

test('totals, change and history are drawn, and a missing day is not a zero', async ({ page }) => {
  await page.route(DATA, (r) => r.fulfill(serve([day('2026-12-01', 40), day('2026-12-02', 44, null), day('2026-12-03', 49)])));
  await page.goto('stats.html');
  await expect(page.locator('#stats-status')).toHaveText('Last saved 3 Dec 2026');
  const first = page.locator('.stat-card').first();
  await expect(first.locator('.stat-value')).toHaveText('49');
  await expect(first.locator('.stat-delta')).toHaveText('+9 since 1 Dec 2026');
  await first.locator('svg').focus();
  await page.keyboard.press('ArrowLeft');
  await expect(first.locator('.stat-delta')).toHaveText('44 on 2 Dec 2026');
  const docker = page.locator('.stat-card', { hasText: 'Docker image' });
  expect((await docker.locator('path').getAttribute('d'))!.match(/[ML]/g)).toHaveLength(2);
  await expect(page.locator('#by-release')).toContainText('v9.9.9');
});

test('one saved day shows the numbers without a chart', async ({ page }) => {
  await page.route(DATA, (r) => r.fulfill(serve([day('2026-12-01', 40)])));
  await page.goto('stats.html');
  await expect(page.locator('.stat-card').first()).toContainText('First saved 1 Dec 2026');
  await expect(page.locator('.stat-card svg')).toHaveCount(0);
});

test('a failed load says so', async ({ page }) => {
  await page.route(DATA, (r) => r.fulfill({ status: 404, headers: { 'access-control-allow-origin': '*' } }));
  await page.goto('stats.html');
  await expect(page.locator('#stats-status')).toContainText('could not be loaded');
});

test('it does not scroll sideways on a phone', async ({ page }) => {
  await page.setViewportSize({ width: 420, height: 900 });
  await page.route(DATA, (r) => r.fulfill(serve([day('2026-12-01', 40), day('2026-12-03', 49)])));
  await page.goto('stats.html');
  await expect(page.locator('.stat-card')).toHaveCount(6);
  expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(421);
});

test('no page links to it, and search engines are asked to leave it out', async ({ page }) => {
  for (const name of ['index.html', 'faq.html', 'privacy.html', 'visualizers.html']) {
    expect(readFileSync(join(__dirname, '..', name), 'utf8')).not.toContain('stats.html');
  }
  await page.route(DATA, (r) => r.fulfill(serve([day('2026-12-01', 40)])));
  await page.goto('stats.html');
  await expect(page.locator('meta[name="robots"]')).toHaveAttribute('content', /noindex/);
});
