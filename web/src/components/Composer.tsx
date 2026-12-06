import { useId, useRef, useState } from 'react';
import { checkUpload } from '../api';
import type { QuickReply } from '../api';
import { PrivacyNote } from './PrivacyNote';

interface Props {
  busy: boolean;
  cooldown: number;
  consent: boolean;
  onConsent: (v: boolean) => void;
  onSend: (text: string) => void;
  onStop: () => void;
  onUpload: (f: File) => void;
  quick: QuickReply[];
}

export function Composer({ busy, cooldown, consent, onConsent, onSend, onStop, onUpload, quick }: Props) {
  const [text, setText] = useState('');
  const [share, setShare] = useState(false);
  const [paste, setPaste] = useState('');
  const [fileError, setFileError] = useState<string | null>(null);
  const fileRef = useRef<HTMLInputElement>(null);
  const uid = useId();
  const blocked = busy || cooldown > 0;

  const submit = () => {
    if (!text.trim() || blocked) return;
    onSend(text);
    setText('');
  };
  const submitPaste = () => {
    if (!paste.trim() || blocked) return;
    onSend(paste);
    setPaste('');
    setShare(false);
  };
  const pick = (f: File | undefined) => {
    if (!f) return;
    const problem = checkUpload(f);
    if (problem) {
      setFileError(problem);
    } else {
      setFileError(null);
      setShare(false);
      onUpload(f);
    }
    if (fileRef.current) fileRef.current.value = '';
  };

  return (
    <div className="composer">
      {quick.length > 0 && !busy && (
        <ul className="chips-row quick" aria-label="Suggested replies">
          {quick.map((q) => (
            <li key={q.label}><button type="button" className="chip" disabled={blocked} onClick={() => onSend(q.value)}>{q.label}</button></li>
          ))}
        </ul>
      )}
      {share && (
        <div className="share" role="group" aria-labelledby={`${uid}-share`}>
          <h3 id={`${uid}-share`}>Share your profile</h3>
          <PrivacyNote id={`${uid}-priv`} />
          <label htmlFor={`${uid}-paste`}>Paste your LinkedIn About/Experience text</label>
          <textarea id={`${uid}-paste`} rows={6} value={paste} onChange={(e) => setPaste(e.target.value)} aria-describedby={`${uid}-priv`} maxLength={12000} />
          <div className="row">
            <button type="button" className="btn primary" disabled={!paste.trim() || blocked} onClick={submitPaste}>Send pasted text</button>
            <button type="button" className="btn" disabled={blocked} onClick={() => fileRef.current?.click()}>Upload PDF, .txt or .md (max 5 MB)</button>
            <button type="button" className="btn ghost" onClick={() => setShare(false)}>Cancel</button>
          </div>
        </div>
      )}
      {fileError && <p className="err" role="alert">{fileError}</p>}
      <input ref={fileRef} type="file" accept=".pdf,.txt,.md,application/pdf,text/plain,text/markdown" hidden data-testid="file-input" aria-label="Upload profile file" onChange={(e) => pick(e.target.files?.[0])} />
      <div className="input-row">
        <label htmlFor={`${uid}-msg`} className="sr-only">Message to the advisor</label>
        <textarea
          id={`${uid}-msg`}
          rows={2}
          placeholder={cooldown > 0 ? `Please wait ${cooldown}s...` : 'Ask about courses, or tell me about your background and goals'}
          value={text}
          maxLength={12000}
          onChange={(e) => setText(e.target.value)}
          onKeyDown={(e) => {
            if (e.key === 'Enter' && !e.shiftKey && !e.nativeEvent.isComposing) {
              e.preventDefault();
              submit();
            }
          }}
        />
        <div className="actions">
          {busy ? (
            <button type="button" className="btn danger" onClick={onStop}>Stop</button>
          ) : (
            <button type="button" className="btn cta" disabled={!text.trim() || blocked} onClick={submit}>{cooldown > 0 ? `Wait ${cooldown}s` : 'Send'}</button>
          )}
          <button type="button" className="btn" aria-expanded={share} onClick={() => setShare((s) => !s)}>Share profile</button>
        </div>
      </div>
      <div className="consent">
        <label>
          <input type="checkbox" checked={consent} onChange={(e) => onConsent(e.target.checked)} /> Remember my profile for next time
        </label>
        <p className="hint">If ticked, the advisor keeps your background and goals (not the file or chat text) so you do not have to repeat them. Off by default. &ldquo;Forget me&rdquo; deletes it.</p>
      </div>
    </div>
  );
}
