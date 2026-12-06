import { describe, expect, it } from 'vitest';
import { renderMarkdown, safeHttpUrl } from './markdown';

describe('renderMarkdown', () => {
  it('renders basic markdown', () => {
    const h = renderMarkdown('**bold** and\n\n- one\n- two');
    expect(h).toContain('<strong>bold</strong>');
    expect(h).toContain('<li>one</li>');
  });
  it('strips <script> and event handlers', () => {
    const h = renderMarkdown('hi <script>alert(1)</script> <img src=x onerror=alert(1)> <b onclick="x()">b</b>');
    // raw HTML is escaped into inert text; parse the result and prove no live element/handler exists
    const doc = new DOMParser().parseFromString(h, 'text/html');
    expect(doc.querySelector('script, img, [onerror], [onclick]')).toBeNull();
    expect(doc.body.textContent).toContain('alert(1)');
  });
  it('removes javascript: / data: links but keeps text', () => {
    const h = renderMarkdown('[click](javascript:alert(1)) [d](data:text/html;base64,AAAA) [v](vbscript:x)');
    expect(h).not.toMatch(/javascript:|data:|vbscript:/i);
    expect(h).toContain('click');
  });
  it('opens http(s) links in a new tab with noopener noreferrer', () => {
    const h = renderMarkdown('[ok](https://example.org/a) [plain](http://example.org)');
    expect(h.match(/target="_blank"/g)).toHaveLength(2);
    expect(h.match(/rel="noopener noreferrer"/g)).toHaveLength(2);
  });
  it('drops mailto: and relative links', () => {
    const h = renderMarkdown('[m](mailto:a@b.c) [r](/x)');
    expect(h).not.toContain('href');
  });
});

describe('safeHttpUrl', () => {
  it('only http/https', () => {
    expect(safeHttpUrl('https://a.b/c')).toBe('https://a.b/c');
    expect(safeHttpUrl('javascript:alert(1)')).toBeNull();
    expect(safeHttpUrl('not a url')).toBeNull();
  });
});
