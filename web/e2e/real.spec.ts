// Manual smoke against the REAL API through `npm run dev` (proxy /api -> :8000). Run: REAL=1 npx playwright test e2e/real.spec.ts
import { expect, test } from '@playwright/test';

test.skip(!process.env.REAL, 'set REAL=1 and start `npm run dev` + the API');
test.setTimeout(240_000);

test('real API: chip -> question -> cards', async ({ page }) => {
  await page.goto('http://localhost:5173/');
  const t0 = Date.now();
  await page.getByRole('button', { name: 'Software developer' }).click();
  await expect(page.getByTestId('msg-bot').first()).toContainText(/\S{3}/, { timeout: 200_000 });
  await expect(page.getByRole('button', { name: 'Send' })).toBeVisible({ timeout: 200_000 });
  console.log('turn1 ms', Date.now() - t0);
  const t1 = Date.now();
  await page.getByRole('textbox', { name: 'Message to the advisor' }).fill('I want to become an ML engineer and can study 6 hours per week');
  await page.keyboard.press('Enter');
  await expect(page.getByTestId('rec-card').first()).toBeVisible({ timeout: 200_000 });
  await expect(page.getByRole('button', { name: /Send|Wait/ }).first()).toBeVisible({ timeout: 200_000 });
  console.log('turn2 ms', Date.now() - t1, 'cards', await page.getByTestId('rec-card').count());
  await page.screenshot({ path: 'docs/real-api.png' });
  await page.getByRole('tab', { name: 'Graph' }).click();
  await expect(page.getByRole('img', { name: /connect to your/ })).toBeVisible();
});
