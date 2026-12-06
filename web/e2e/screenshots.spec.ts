// Generates docs/*.png. Run: SHOTS=1 npx playwright test e2e/screenshots.spec.ts
import { test } from '@playwright/test';
import type { Page } from '@playwright/test';

test.skip(!process.env.SHOTS, 'set SHOTS=1');

async function converse(page: Page) {
  await page.getByRole('button', { name: 'Software developer' }).click();
  await page.getByRole('button', { name: 'ML Engineer' }).click();
  await page.getByTestId('rec-card').first().waitFor();
  await page.getByTestId('path-block').waitFor();
  await page.getByRole('button', { name: 'Stop' }).waitFor({ state: 'hidden' });
}

test('screenshots', async ({ browser }) => {
  for (const theme of ['light', 'dark', 'ocean', 'sunset']) {
    const ctx = await browser.newContext({ viewport: { width: 1360, height: 900 } });
    await ctx.addInitScript((t) => localStorage.setItem('aivu-theme', t), theme);
    const p = await ctx.newPage();
    await p.goto('/');
    await p.screenshot({ path: `docs/welcome-${theme}.png` });
    await converse(p);
    await p.evaluate(() => window.scrollTo(0, 0));
    await p.locator('.log').evaluate((log) => {
      const bot = log.querySelectorAll('.msg.bot')[1];
      if (bot) log.scrollTop += bot.getBoundingClientRect().top - log.getBoundingClientRect().top - 8;
    });
    await p.screenshot({ path: `docs/conversation-${theme}.png` });
    await ctx.close();
  }
  const mob = await browser.newContext({ viewport: { width: 390, height: 1500 }, deviceScaleFactor: 2 });
  await mob.addInitScript(() => localStorage.setItem('aivu-theme', 'light'));
  const p = await mob.newPage();
  await p.goto('/');
  await p.screenshot({ path: 'docs/mobile-welcome.png' });
  await converse(p);
  await p.getByTestId('msg-bot').last().evaluate((e) => e.scrollIntoView({ block: 'start' }));
  await p.screenshot({ path: 'docs/mobile.png' });
  await mob.close();
});
