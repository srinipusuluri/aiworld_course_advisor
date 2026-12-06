import { useCallback, useEffect, useRef, useState } from 'react';
import { BACKGROUND_CHIPS } from '../lib/labels';
import { loadTheme, saveTheme, THEMES } from '../lib/identity';
import type { ThemeName } from '../lib/identity';
import { useAdvisor } from '../state/useAdvisor';
import { Composer } from './Composer';
import { ConfirmDialog } from './ConfirmDialog';
import { Message } from './Message';
import { PathPanel } from './PathPanel';

export const PORTAL_URL = 'https://srinipusuluri.github.io/AIWorld/';
const THEME_COLOR: Record<ThemeName, string> = { light: '#102b62', dark: '#0a1430', ocean: '#053b4a', sunset: '#5a1a3a' };
const THEME_LABEL: Record<ThemeName, string> = { light: 'Light', dark: 'Dark', ocean: 'Ocean', sunset: 'Sunset' };

function useTheme() {
  const [theme, setTheme] = useState<ThemeName>(() => {
    const t = loadTheme();
    if (t) return t;
    return typeof matchMedia === 'function' && matchMedia('(prefers-color-scheme: dark)').matches ? 'dark' : 'light';
  });
  useEffect(() => {
    document.documentElement.dataset.theme = theme;
    document.querySelector('meta[name="theme-color"]')?.setAttribute('content', THEME_COLOR[theme]);
  }, [theme]);
  const choose = useCallback((t: ThemeName) => { saveTheme(t); setTheme(t); }, []);
  return [theme, choose] as const;
}

export function App() {
  const a = useAdvisor();
  const [theme, setTheme] = useTheme();
  const [confirmForget, setConfirmForget] = useState(false);
  const forgetBtn = useRef<HTMLButtonElement>(null);
  const endRef = useRef<HTMLDivElement>(null);
  const finals = a.messages.filter((m) => m.final).length;

  useEffect(() => {
    endRef.current?.scrollIntoView?.({ block: 'end' });
  }, [a.messages]);

  const closeForget = () => { setConfirmForget(false); setTimeout(() => forgetBtn.current?.focus(), 0); };
  const last = a.messages[a.messages.length - 1];
  const welcome = a.messages.length === 0;

  return (
    <div className="app">
      <a className="skip" href="#composer-area">Skip to message box</a>
      <header className="top">
        <div className="top-in">
          <a className="brand" href={PORTAL_URL} target="_blank" rel="noopener noreferrer" aria-label="AI Virtual University portal (opens in a new tab)">
            <img className="logo" src="./favicon.png" alt="" width="36" height="36" />
            <span><strong>AI Virtual University</strong><span className="dot"> &middot; </span><span className="brand-sub">Course Advisor</span></span>
          </a>
          <nav className="top-actions" aria-label="Tools">
            <a className="btn ghost portal-link" href={PORTAL_URL} target="_blank" rel="noopener noreferrer">Portal<span className="sr-only"> (opens in a new tab)</span></a>
            <div className="themes" role="group" aria-label="Theme">
              {THEMES.map((t) => (
                <button key={t} type="button" className={`theme-btn t-${t}`} aria-pressed={theme === t} onClick={() => setTheme(t)} title={`${THEME_LABEL[t]} theme`}>
                  <span className="swatch" aria-hidden="true" /><span className="theme-name">{THEME_LABEL[t]}</span>
                </button>
              ))}
            </div>
            <button type="button" className="btn" onClick={a.startNew}>New chat</button>
            <button type="button" className="btn danger" ref={forgetBtn} onClick={() => setConfirmForget(true)}>Forget me</button>
          </nav>
        </div>
      </header>

      <main className="layout">
        <section className="chat" aria-label="Conversation">
          {a.notice && <p className="notice" role="status" data-testid="notice">{a.notice}</p>}
          <div className="log" role="log" aria-live="polite" aria-relevant="additions text" aria-busy={a.busy} tabIndex={0} aria-label="Chat messages">
            {welcome ? (
              <div className="welcome" data-testid="welcome">
                <div className="hero">
                  <p className="eyebrow">Learn &bull; Build &bull; Certify</p>
                  <h2>Find your path through AI, in the right order.</h2>
                  <p>Tell me about your background and where you want to go. I will suggest AIVU programs and courses, in a sensible order, with the reasons why.</p>
                </div>
                <h3 className="pick">Start by picking the closest background</h3>
                <ul className="bg-grid" aria-label="Choose your background">
                  {BACKGROUND_CHIPS.map((c) => (
                    <li key={c.label}>
                      <button type="button" className="bg-card" disabled={a.busy || a.cooldown > 0} onClick={() => void a.send(c.value)}>
                        <span className="bg-icon" aria-hidden="true">{c.icon}</span>
                        <span className="bg-text"><strong>{c.label}</strong><small>{c.hint}</small></span>
                      </button>
                    </li>
                  ))}
                </ul>
                <p className="muted small">Or type below, paste your LinkedIn About/Experience text, or upload a PDF with &ldquo;Share profile&rdquo;.</p>
              </div>
            ) : (
              a.messages.map((m) => <Message key={m.id} msg={m} />)
            )}
            {a.progress && (
              <p className="progress" role="status" data-testid="progress"><span className="spinner" aria-hidden="true" />{a.progress}...</p>
            )}
            <div ref={endRef} />
          </div>
          <div id="composer-area">
            <Composer
              busy={a.busy}
              cooldown={a.cooldown}
              consent={a.consent}
              onConsent={a.setConsent}
              onSend={(t) => void a.send(t)}
              onStop={a.stop}
              onUpload={(f) => void a.upload(f)}
              quick={last && !last.streaming ? a.quick : []}
            />
          </div>
        </section>
        <PathPanel plan={a.plan} profile={a.profile} client={a.client} studentId={a.identity.studentId} threadId={a.identity.threadId} version={finals} />
      </main>

      <footer className="foot">
        <div className="foot-in">
          <span><strong>AI Virtual University</strong> &middot; Learn &bull; Build &bull; Certify</span>
          <span>Recommendations come only from the AIVU catalog. <a href={PORTAL_URL} target="_blank" rel="noopener noreferrer">Open the portal<span className="sr-only"> (opens in a new tab)</span></a></span>
        </div>
      </footer>

      <ConfirmDialog
        open={confirmForget}
        title="Forget me?"
        confirmLabel="Delete everything"
        danger
        onCancel={closeForget}
        onConfirm={() => { closeForget(); void a.forgetMe(); }}
      >
        <p>This permanently deletes your saved profile, recommendations and conversations from the server, and clears this device. It cannot be undone.</p>
      </ConfirmDialog>
    </div>
  );
}
