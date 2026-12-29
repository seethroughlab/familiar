import { test, expect } from '@playwright/test';
import { readFileSync } from 'node:fs';
import { join } from 'node:path';

/**
 * The pages agree with each other and with the product (ADR-0146's cleanup, 2026-10-03).
 *
 * Each case here was a defect on the live site: three different navs, one with an "Ask" link to
 * the features section; a FAQ that linked the App Store review demo and said "One compose up"; a
 * privacy page naming a community-cache host the server stopped using (the cache itself went
 * with ADR-0159, and the pages now say nothing of it); and a visualizer page
 * whose renderer split every sentence into its own paragraph and linked ADRs at paths that 404.
 */
const PAGES = ['index.html', 'faq.html', 'privacy.html', 'visualizers.html', 'stats.html'];
const NAV = ['Features', 'Compare', 'FAQ', 'Install'];

test.describe('every page', () => {
  for (const name of PAGES) {
    test(`${name} has the shared nav and footer`, async ({ page }) => {
      await page.goto(name);
      await expect(page.locator('.topnav-links a')).toHaveText(NAV);
      // GitHub belongs to the footer now (ADR-0146 point 5), and "Ask" pointed at #features.
      await expect(page.locator('.topnav-links')).not.toContainText('GitHub');
      await expect(page.locator('.topnav-links')).not.toContainText('Ask');
      const footer = page.locator('footer');
      for (const link of ['GitHub', 'Docs', 'FAQ', 'Privacy', 'Report a bug']) {
        await expect(footer.getByRole('link', { name: link })).toHaveCount(1);
      }
    });
  }
});

test('the FAQ links no demo, says nothing of compose, and answers Windows and Android', async ({ page }) => {
  await page.goto('faq.html');
  const main = page.locator('main');
  // The demo exists for App Store review (ADR-0038); index.html removed its link on purpose.
  await expect(page.locator('a[href*="familiar-demo"]')).toHaveCount(0);
  await expect(main).not.toContainText('compose up');
  await expect(main).not.toContainText('AI playlists');
  const answer = page.locator('details', { hasText: 'Windows or Android' });
  await expect(answer.locator('a[href*="ADR-0147"]')).toHaveCount(1);
  // Android is out (ADR-0185); Windows still waits on the Mac (ADR-0147).
  await expect(answer.locator('a[href*="play.google.com"][href$="id=com.seethroughlab.familiar"]')).toHaveCount(1);
});

test('no page offers the community cache, which the server no longer has', async ({ page }) => {
  // ADR-0159 removed it. The privacy page listed its host as somewhere the server sends data, so
  // a page still naming it would be a privacy claim about code that does not exist.
  const source = readFileSync(join(__dirname, '..', '..', 'backend', 'app', 'services', 'app_settings.py'), 'utf8');
  expect(source).not.toMatch(/^\s*community_cache_\w+\s*:/m);
  for (const name of PAGES) {
    await page.goto(name);
    await expect(page.locator('main')).not.toContainText(/community (analysis )?cache/i);
    await expect(page.locator('main')).not.toContainText('clapback.seethroughlab.com');
  }
  await page.goto('privacy.html');
  await expect(page.locator('main')).not.toContainText('familiar-demo');
});

test('the visualizer page renders the document as paragraphs and links that resolve', async ({ page }) => {
  await page.goto('visualizers.html');
  // ADR links were relative to docs/ in the repository and 404'd on the site.
  await expect(page.locator('main a[href^="decisions/"]')).toHaveCount(0);
  // Blockquote markers were printed as text.
  const prose = await page.locator('main p, main li').allTextContents();
  expect(prose.filter((t) => t.trim().startsWith('>'))).toEqual([]);
  // Every source line was its own <p>, so sentences broke mid-way: no paragraph should end
  // without finishing its sentence.
  const unfinished = (await page.locator('main > p').allTextContents())
    .map((t) => t.trim())
    .filter((t) => t.length > 40 && !/[.:!?)"'`—…]$/.test(t));
  expect(unfinished).toEqual([]);
});

// The Play listing's data safety answers declare what Google's code scanner sends Google. The
// privacy page is the listing's policy, so it has to say the same, and name the store it is in.
test('the privacy page covers the Android app and what its code scanner sends', async ({ page }) => {
  await page.goto('privacy.html');
  const main = page.locator('main');
  await expect(main).toContainText('Android phone');
  await expect(main).toContainText('Google Play');
  await expect(main).toContainText('Android Keystore');
  await expect(main.locator('a[href="https://developers.google.com/ml-kit/android-data-disclosure"]')).toHaveCount(1);
});
