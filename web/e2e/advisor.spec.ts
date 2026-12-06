import { expect, test } from '@playwright/test';
import type { Page } from '@playwright/test';

const MOCK = 'http://127.0.0.1:8787';

test.beforeEach(async ({ page }) => {
  await page.addInitScript(() => { (window as unknown as { __pwned?: number }).__pwned = 0; });
  await page.goto('/');
});

async function startConversation(page: Page) {
  await page.getByRole('button', { name: 'Software developer' }).click();
  await expect(page.getByTestId('msg-bot').first()).toContainText('What role would you like');
  await expect(page.getByRole('button', { name: 'Stop' })).toBeHidden();
  await page.getByRole('textbox', { name: 'Message to the advisor' }).fill('I want to become an ML Engineer, 6 hours per week');
  await page.keyboard.press('Enter');
  await expect(page.getByTestId('rec-card')).toHaveCount(4);   // may be the early `plan` event
  await expect(page.getByRole('button', { name: 'Stop' })).toBeHidden();   // turn finished (final received and saved)
}

test('welcome chips -> conversation -> cards -> path panel', async ({ page }) => {
  await expect(page.getByTestId('welcome')).toBeVisible();
  await expect(page.getByRole('list', { name: 'Choose your background' }).getByRole('button')).toHaveCount(6);
  await expect(page.getByTestId('path-empty')).toBeVisible();

  await page.getByRole('button', { name: 'Software developer' }).click();
  await expect(page.getByTestId('msg-user').first()).toContainText('software developer');
  await expect(page.getByTestId('msg-bot').first()).toContainText('What role would you like');
  // quick replies from final
  await expect(page.getByRole('list', { name: 'Suggested replies' }).getByRole('button', { name: 'ML Engineer' })).toBeVisible();
  await expect(page.getByTestId('profile-summary')).toContainText('Software developer');
  await expect(page.getByTestId('missing')).toContainText('your goal');

  await page.getByRole('button', { name: 'ML Engineer' }).click();
  const cards = page.getByTestId('rec-card');
  await expect(cards).toHaveCount(4); // 3 recommendations + 1 optional prerequisite
  const first = cards.first();
  await expect(first).toContainText('Python for AI');
  await expect(first).toContainText('Foundation');
  await expect(first).not.toContainText('36 h');
  await expect(first).toContainText('Portal duration');
  await expect(first).toContainText('8–12 weeks');
  await expect(first).toContainText('~6–8 weeks');
  await expect(first).toContainText('rough estimate');
  await expect(first).toContainText('Why this matches you');
  await expect(first).toContainText('Getting started');
  await expect(first.getByRole('link', { name: /Free guide: Python/ })).toHaveAttribute('href', 'https://example.org/guides/python/');
  await expect(first.getByTestId('breadcrumb')).toHaveText('Programs → Python for AI');
  const open = first.getByRole('link', { name: /Open in portal/ });
  await expect(open).toHaveAttribute('target', '_blank');
  await expect(open).toHaveAttribute('rel', 'noopener noreferrer');
  await expect(cards.nth(3)).toContainText('Prerequisite');

  const path = page.getByTestId('path-block');
  await expect(path).toContainText('Path to ML Engineer');
  await expect(path.getByRole('listitem').filter({ hasText: 'Machine Learning Essentials' }).first()).toBeVisible();
  await expect(path).not.toContainText('168 h');
  await expect(path.getByTestId('path-totals')).toContainText('36–50 weeks');
  await expect(path.getByTestId('path-totals')).toContainText('24–34 weeks');
  await expect(path).toContainText('6-Month Track');
  await expect(path).toContainText('low fit');
  await expect(path).toContainText('assumed for your background');
  await expect(page.getByTestId('missing')).toHaveCount(0);

  // lazy graph tab
  await page.getByRole('tab', { name: 'Graph' }).click();
  await expect(page.getByRole('img', { name: /connect to your background/ })).toBeVisible();
});

test('streams tokens live and Stop aborts', async ({ page }) => {
  await page.getByRole('textbox', { name: 'Message to the advisor' }).fill('SLOW hello there about my profile');
  await page.keyboard.press('Enter');
  await expect(page.getByTestId('progress')).toBeVisible();
  const stop = page.getByRole('button', { name: 'Stop' });
  await expect(stop).toBeVisible();
  await expect(page.getByTestId('msg-bot')).toContainText(/\S/); // partial text present while streaming
  await stop.click();
  await expect(page.getByText('Stopped. You can send another message.')).toBeVisible();
  await expect(page.getByRole('button', { name: 'Send' })).toBeVisible();
});

test('rate limit, busy, too long, validation and stream errors are friendly', async ({ page }) => {
  const box = page.getByRole('textbox', { name: 'Message to the advisor' });
  await box.fill('TRIGGER_429');
  await page.keyboard.press('Enter');
  await expect(page.getByRole('alert').filter({ hasText: 'a little fast' })).toContainText('about 2 seconds');
  await expect(page.getByRole('button', { name: /Wait \d/ })).toBeDisabled();
  await expect(page.getByRole('button', { name: 'Send' })).toBeDisabled(); // empty box; enabled again after cooldown with text
  for (const [trigger, text] of [['TRIGGER_409', 'still answering'], ['TRIGGER_413', 'too long'], ['TRIGGER_422', 'not accepted'], ['TRIGGER_ERROR', 'hit a problem']] as const) {
    await expect(box).toHaveAttribute('placeholder', /Ask about courses/, { timeout: 5000 });
    await box.fill(trigger);
    await page.keyboard.press('Enter');
    await expect(page.getByRole('alert').filter({ hasText: text }).last()).toBeVisible();
  }
});

test('hostile markdown is sanitized', async ({ page }) => {
  await page.getByRole('textbox', { name: 'Message to the advisor' }).fill('XSS please');
  await page.keyboard.press('Enter');
  const bot = page.getByTestId('msg-bot').last();
  await expect(bot).toContainText('Safe?');
  await expect(bot.locator('.md').locator('script, img')).toHaveCount(0);
  await expect(bot.locator('a[href^="javascript"]')).toHaveCount(0);
  await expect(bot.getByRole('link', { name: 'ok' })).toHaveAttribute('rel', 'noopener noreferrer');
  expect(await page.evaluate(() => (window as unknown as { __pwned?: number }).__pwned)).toBe(0);
});

test('new conversation keeps the student, changes the thread', async ({ page }) => {
  await startConversation(page);
  const before = await page.evaluate(() => [localStorage.getItem('aivu.student_id'), localStorage.getItem('aivu.thread_id')]);
  await page.getByRole('button', { name: 'New chat' }).click();
  await expect(page.getByTestId('welcome')).toBeVisible();
  const after = await page.evaluate(() => [localStorage.getItem('aivu.student_id'), localStorage.getItem('aivu.thread_id')]);
  expect(after[0]).toBe(before[0]);
  expect(after[1]).not.toBe(before[1]);
});

test('consent checkbox defaults off and is sent', async ({ page }) => {
  const box = page.getByRole('checkbox', { name: 'Remember my profile for next time' });
  await expect(box).not.toBeChecked();
  await box.check();
  const req = page.waitForRequest((r) => r.url().endsWith('/chat'));
  await page.getByRole('button', { name: 'Software developer' }).click();
  expect((await req).postDataJSON()).toMatchObject({ consent_stored: true });
});

test('forget me: confirm, DELETE, storage cleared, UI reset', async ({ page, request }) => {
  await startConversation(page);
  const sid = await page.evaluate(() => localStorage.getItem('aivu.student_id'));
  expect(sid).toBeTruthy();
  await page.getByRole('button', { name: 'Forget me' }).click();
  const dlg = page.getByRole('dialog', { name: 'Forget me?' });
  await expect(dlg).toBeVisible();
  await dlg.getByRole('button', { name: 'Cancel' }).click();
  await expect(dlg).toBeHidden();
  expect(await page.evaluate(() => localStorage.getItem('aivu.student_id'))).toBe(sid);

  await page.getByRole('button', { name: 'Forget me' }).click();
  await page.getByRole('dialog').getByRole('button', { name: 'Delete everything' }).click();
  await expect(page.getByTestId('notice')).toContainText('deleted');
  await expect(page.getByTestId('welcome')).toBeVisible();
  await expect(page.getByTestId('rec-card')).toHaveCount(0);
  const now = await page.evaluate(() => localStorage.getItem('aivu.student_id'));
  expect(now).not.toBe(sid);
  const deleted = await (await request.get(`${MOCK}/__deleted`)).json() as { ids: string[] };
  expect(deleted.ids).toContain(sid);
});

test('upload: client-side type check, server error, then success', async ({ page }) => {
  await page.getByRole('button', { name: 'Share profile' }).click();
  await expect(page.getByRole('group', { name: 'Share your profile' }).getByText(/never store the file itself/)).toBeVisible();
  const input = page.getByTestId('file-input');

  await input.setInputFiles({ name: 'cv.docx', mimeType: 'application/msword', buffer: Buffer.from('x') });
  await expect(page.getByRole('alert')).toContainText('PDF, .txt or .md');

  await input.setInputFiles({ name: 'scan.pdf', mimeType: 'application/pdf', buffer: Buffer.from('%PDF-1.4 fake') });
  await expect(page.getByRole('alert').filter({ hasText: 'could not find any text' })).toBeVisible();

  await input.setInputFiles({ name: 'resume.txt', mimeType: 'text/plain', buffer: Buffer.from('Senior Java developer, 8 years') });
  await expect(page.getByTestId('rec-card')).toHaveCount(4);
  await expect(page.getByTestId('msg-user').last()).toContainText('resume.txt');
});

test('paste helper sends pasted text', async ({ page }) => {
  await page.getByRole('button', { name: 'Share profile' }).click();
  await page.getByLabel('Paste your LinkedIn About/Experience text').fill('About: I build backend services in Java for 8 years and want to move into ML.');
  await page.getByRole('button', { name: 'Send pasted text' }).click();
  await expect(page.getByTestId('rec-card').first()).toBeVisible();
});

test('Shift+Enter inserts a newline and does not send', async ({ page }) => {
  const box = page.getByRole('textbox', { name: 'Message to the advisor' });
  await box.fill('line one');
  await box.press('Shift+Enter');
  await box.type('line two');
  await expect(box).toHaveValue('line one\nline two');
  await expect(page.getByTestId('welcome')).toBeVisible();
});

test('theme switcher: 4 themes, persisted under aivu-theme, default follows prefers-color-scheme', async ({ browser }) => {
  const ctx = await browser.newContext({ colorScheme: 'dark' });
  const p = await ctx.newPage();
  await p.goto('/');
  await expect(p.locator('html')).toHaveAttribute('data-theme', 'dark');
  const bg = () => p.evaluate(() => getComputedStyle(document.documentElement).getPropertyValue('--bg').trim());
  expect(await bg()).toBe('#0d1220');
  for (const [name, bgv] of [['Ocean', '#eef9f9'], ['Sunset', '#fff7f2'], ['Light', '#f5f8fd']] as const) {
    await p.getByRole('group', { name: 'Theme' }).getByRole('button', { name }).click();
    await expect(p.locator('html')).toHaveAttribute('data-theme', name.toLowerCase());
    expect(await bg()).toBe(bgv);
  }
  await p.reload();
  await expect(p.locator('html')).toHaveAttribute('data-theme', 'light');
  expect(await p.evaluate(() => localStorage.getItem('aivu-theme'))).toBe('light');
  await expect(p.locator('link[rel="icon"]')).toHaveAttribute('href', './favicon.png');
  await expect(p).toHaveTitle('AIVU Course Advisor | Learn • Build • Certify');
  await ctx.close();
});

test('transcript survives a reload (and a new tab) until forgotten', async ({ page, context }) => {
  await startConversation(page);
  await page.reload();
  await expect(page.getByTestId('rec-card')).toHaveCount(4);
  const tab2 = await context.newPage();
  await tab2.goto('/');
  await expect(tab2.getByTestId('rec-card')).toHaveCount(4);
  await tab2.close();
});

test('focus returns to Forget me after closing the dialog', async ({ page }) => {
  const btn = page.getByRole('button', { name: 'Forget me' });
  await btn.click();
  await page.getByRole('dialog').getByRole('button', { name: 'Cancel' }).click();
  await expect(btn).toBeFocused();
});

test('mobile layout stacks the path panel under the chat', async ({ browser }) => {
  const ctx = await browser.newContext({ viewport: { width: 390, height: 800 } });
  const p = await ctx.newPage();
  await p.goto('/');
  const chat = await p.getByRole('region', { name: 'Conversation' }).boundingBox();
  const panel = await p.getByRole('complementary', { name: 'Your learning path' }).boundingBox();
  expect(chat && panel && panel.y >= chat.y + chat.height - 1).toBe(true);
  expect(await p.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth)).toBe(true);
  await ctx.close();
});

test('plan event: cards and path render before the prose finishes, final overwrites', async ({ page }) => {
  await page.getByRole('textbox', { name: 'Message to the advisor' }).fill('SLOW I want to become an ML Engineer');
  await page.keyboard.press('Enter');
  await expect(page.getByRole('button', { name: 'Stop' })).toBeVisible();   // still streaming
  await expect(page.getByTestId('rec-card')).toHaveCount(4);
  await expect(page.getByTestId('path-block')).toContainText('Path to ML Engineer');
  await expect(page.getByRole('button', { name: 'Stop' })).toBeVisible();   // cards arrived before final
  await expect(page.getByRole('button', { name: 'Stop' })).toBeHidden({ timeout: 15000 });
  await expect(page.getByTestId('rec-card')).toHaveCount(4);
});

test('final.guard.unsupported_numbers shows a soft note', async ({ page }) => {
  await page.getByRole('textbox', { name: 'Message to the advisor' }).fill('UNVERIFIED I want to become an ML Engineer');
  await page.keyboard.press('Enter');
  await expect(page.getByTestId('unverified-numbers')).toContainText('could not be checked');
});

test('forget me while a reply is streaming: 409 busy gives a clear retry message and keeps local data', async ({ page }) => {
  await page.getByRole('textbox', { name: 'Message to the advisor' }).fill('SLOW I want to become an ML Engineer');
  await page.keyboard.press('Enter');
  await expect(page.getByRole('button', { name: 'Stop' })).toBeVisible();
  const sid = await page.evaluate(() => localStorage.getItem('aivu.student_id'));
  await page.getByRole('button', { name: 'Forget me' }).click();
  await page.getByRole('dialog').getByRole('button', { name: 'Delete everything' }).click();
  await expect(page.getByTestId('notice')).toContainText('still being answered');
  expect(await page.evaluate(() => localStorage.getItem('aivu.student_id'))).toBe(sid);
});
