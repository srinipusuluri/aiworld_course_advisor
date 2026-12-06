import AxeBuilder from '@axe-core/playwright';
import { expect, test } from '@playwright/test';

for (const theme of ['light', 'dark', 'ocean', 'sunset']) {
  test(`axe: no violations (incl. color contrast) in ${theme} theme, welcome and conversation`, async ({ page }) => {
    await page.addInitScript((t) => localStorage.setItem('aivu-theme', t), theme);
    await page.goto('/');
    const run = async (label: string) => {
      const r = await new AxeBuilder({ page }).withTags(['wcag2a', 'wcag2aa', 'wcag21aa']).analyze();
      expect(r.violations.map((v) => `${label}: ${v.id} ${v.nodes.map((n) => n.target.join(' ')).slice(0, 3).join(' | ')}`)).toEqual([]);
    };
    await run('welcome');
    await page.getByRole('button', { name: 'Software developer' }).click();
    await page.getByRole('button', { name: 'ML Engineer' }).click();
    await expect(page.getByTestId('rec-card')).toHaveCount(4);
    await page.getByRole('button', { name: 'Share profile' }).click();
    await page.getByRole('tab', { name: 'Path' }).waitFor();
    await run('conversation');
  });
}
