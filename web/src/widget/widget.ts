/**
 * Embeddable launcher: <script src="https://host/widget.js" data-api-base="https://api.example.com"></script>
 * Mounts a floating button in a shadow root; the chat app runs in an iframe (loaded on first open) so page CSS/JS cannot touch it.
 * Optional: data-app-url (default: index.html next to widget.js), data-label, data-position="left|right".
 */
export interface WidgetOptions {
  apiBase: string;
  appUrl: string;
  label: string;
  position: 'left' | 'right';
}

export function buildAppUrl(appUrl: string, apiBase: string): string {
  const u = new URL(appUrl, location.href);
  if (!/^https?:$/.test(u.protocol)) throw new Error('data-app-url must be http(s)');
  if (apiBase) {
    if (!/^https?:\/\//i.test(apiBase)) throw new Error('data-api-base must be an http(s) URL');
    u.searchParams.set('api', apiBase);
  }
  return u.href;
}

const CSS = `
:host{all:initial}
*{box-sizing:border-box;font-family:system-ui,-apple-system,"Segoe UI",Roboto,sans-serif}
button.launch{position:fixed;bottom:20px;z-index:2147483000;background:#ffca43;color:#16264b;border:2px solid #102b62;border-radius:999px;padding:12px 20px;font-size:15px;font-weight:700;cursor:pointer;box-shadow:0 8px 24px rgba(16,43,98,.4)}
button.launch:hover{background:#ffd56b}
button.launch:focus-visible,button.close:focus-visible{outline:3px solid #f59e0b;outline-offset:2px}
.right{right:20px}.left{left:20px}
.panel{position:fixed;bottom:76px;z-index:2147483000;width:min(440px,calc(100vw - 24px));height:min(680px,calc(100vh - 100px));background:#fff;border-radius:16px;overflow:hidden;box-shadow:0 16px 48px rgba(16,42,94,.45);border:1px solid #102b62;display:none;flex-direction:column}
.panel.open{display:flex}
.bar{background:linear-gradient(115deg,#102b62,#1769d2 62%,#6d50ce);color:#fff;display:flex;justify-content:space-between;align-items:center;padding:8px 12px;font-size:14px;font-weight:700}
button.close{background:transparent;color:#fff;border:1px solid rgba(255,255,255,.6);border-radius:8px;padding:2px 10px;cursor:pointer;font-size:14px}
iframe{flex:1;border:0;width:100%}
@media(max-width:520px){.panel{inset:0;width:100%;height:100%;border-radius:0;bottom:0}}
`;

export function mount(opts: WidgetOptions, host: HTMLElement = document.body): HTMLElement {
  const el = document.createElement('div');
  el.setAttribute('data-aivu-widget', '');
  const root = el.attachShadow({ mode: 'open' });
  const style = document.createElement('style');
  style.textContent = CSS;
  const btn = document.createElement('button');
  btn.className = `launch ${opts.position}`;
  btn.type = 'button';
  btn.textContent = opts.label;
  btn.setAttribute('aria-expanded', 'false');
  btn.setAttribute('aria-controls', 'aivu-panel');
  const panel = document.createElement('div');
  panel.id = 'aivu-panel';
  panel.className = `panel ${opts.position}`;
  panel.setAttribute('role', 'dialog');
  panel.setAttribute('aria-label', 'AIVU Course Advisor');
  const bar = document.createElement('div');
  bar.className = 'bar';
  const title = document.createElement('span');
  title.textContent = 'AIVU Course Advisor';
  const close = document.createElement('button');
  close.className = 'close';
  close.type = 'button';
  close.textContent = 'Close';
  bar.append(title, close);
  panel.append(bar);
  root.append(style, btn, panel);

  let frame: HTMLIFrameElement | null = null;
  const setOpen = (open: boolean) => {
    panel.classList.toggle('open', open);
    btn.setAttribute('aria-expanded', String(open));
    if (open && !frame) {
      frame = document.createElement('iframe');
      frame.title = 'AIVU Course Advisor chat';
      frame.src = buildAppUrl(opts.appUrl, opts.apiBase);
      frame.allow = 'clipboard-write';
      panel.append(frame);
    }
    if (open) frame?.focus();
    else btn.focus();
  };
  btn.addEventListener('click', () => setOpen(!panel.classList.contains('open')));
  close.addEventListener('click', () => setOpen(false));
  root.addEventListener('keydown', (e) => { if ((e as KeyboardEvent).key === 'Escape') setOpen(false); });
  host.append(el);
  return el;
}

function autoInit(): void {
  const script = document.currentScript as HTMLScriptElement | null;
  if (!script) return;
  const appUrl = script.dataset.appUrl ?? new URL('index.html', script.src).href;
  mount({
    apiBase: script.dataset.apiBase ?? '',
    appUrl,
    label: script.dataset.label ?? 'Ask the course advisor',
    position: script.dataset.position === 'left' ? 'left' : 'right',
  });
}

if (typeof document !== 'undefined') autoInit();
