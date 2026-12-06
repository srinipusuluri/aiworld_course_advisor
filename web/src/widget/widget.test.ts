import { describe, expect, it } from 'vitest';
import { buildAppUrl, mount } from './widget';

describe('widget', () => {
  it('builds the iframe URL with the api base', () => {
    expect(buildAppUrl('https://cdn.x/index.html', 'https://api.x')).toBe('https://cdn.x/index.html?api=https%3A%2F%2Fapi.x');
    expect(() => buildAppUrl('javascript:1', '')).toThrow();
    expect(() => buildAppUrl('https://cdn.x/', 'javascript:1')).toThrow();
  });
  it('mounts a launcher that lazily creates the iframe', () => {
    const el = mount({ apiBase: 'https://api.x', appUrl: 'https://cdn.x/index.html', label: 'Ask', position: 'right' });
    const root = el.shadowRoot;
    expect(root?.querySelector('iframe')).toBeNull();
    root?.querySelector<HTMLButtonElement>('button.launch')?.click();
    expect(root?.querySelector('iframe')?.src).toContain('api=');
    expect(root?.querySelector('.panel')?.classList.contains('open')).toBe(true);
  });
});
