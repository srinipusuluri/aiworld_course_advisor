import { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import { AdvisorClient, ApiError, friendlyMessage, parseFinal, resolveApiBase } from '../api';
import type { FinalPayload, LearningPath, PlanPayload, ProfileSummary, QuickReply, RecommendationCard } from '../api';
import { statusLabel } from '../lib/labels';
import { clearAll, loadConsent, loadIdentity, newThread, saveConsent } from '../lib/identity';
import type { Identity } from '../lib/identity';

export interface ChatMessage {
  id: string;
  role: 'user' | 'assistant';
  text: string;
  streaming?: boolean;
  stopped?: boolean;
  final?: FinalPayload;
  /** cards/path from the early SSE `plan` event; `final` supersedes it */
  early?: PlanPayload;
  /** error shown inline as an assistant-side notice */
  error?: string;
}

export interface PlanState {
  path: LearningPath | null;
  cards: RecommendationCard[];
  prerequisites: RecommendationCard[];
}

const STORE_KEY = 'aivu.messages';

interface StoredMessage { role: 'user' | 'assistant'; text: string; final?: unknown }

function loadMessages(threadId: string): ChatMessage[] {
  try {
    const raw = localStorage.getItem(`${STORE_KEY}.${threadId}`);
    if (!raw) return [];
    const arr: unknown = JSON.parse(raw);
    if (!Array.isArray(arr)) return [];
    return (arr as StoredMessage[]).map((m, i) => {
      const msg: ChatMessage = { id: `r${i}`, role: m.role === 'user' ? 'user' : 'assistant', text: String(m.text) };
      if (m.final) msg.final = parseFinal(m.final);
      return msg;
    });
  } catch {
    return [];
  }
}

function saveMessages(threadId: string, msgs: ChatMessage[]): void {
  try {
    const out: StoredMessage[] = msgs.filter((m) => !m.streaming && !m.error).map((m) => ({ role: m.role, text: m.text, final: m.final }));
    localStorage.setItem(`${STORE_KEY}.${threadId}`, JSON.stringify(out));
  } catch {
    /* quota or blocked */
  }
}

function derivePlan(msgs: ChatMessage[]): { plan: PlanState | null; profile: ProfileSummary | null; quick: QuickReply[]; returning: boolean } {
  let plan: PlanState | null = null;
  let profile: ProfileSummary | null = null;
  let quick: QuickReply[] = [];
  let returning = false;
  for (const m of msgs) {
    if (!m.final) {
      if (m.early?.path) plan = { path: m.early.path, cards: m.early.recommendations, prerequisites: m.early.prerequisites };
      continue;
    }
    profile = m.final.profile;
    quick = m.final.quick_replies;
    returning = returning || m.final.returning;
    if (m.final.path) plan = { path: m.final.path, cards: m.final.recommendations, prerequisites: m.final.prerequisites };
  }
  return { plan, profile, quick, returning };
}

let seq = 0;
const nid = () => `m${Date.now().toString(36)}${(seq++).toString(36)}`;

export function useAdvisor() {
  const client = useMemo(() => new AdvisorClient(resolveApiBase()), []);
  const [identity, setIdentity] = useState<Identity>(() => loadIdentity());
  const [consent, setConsentState] = useState<boolean>(() => loadConsent());
  const [messages, setMessages] = useState<ChatMessage[]>(() => loadMessages(loadIdentity().threadId));
  const [busy, setBusy] = useState(false);
  const [progress, setProgress] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);
  const [cooldown, setCooldown] = useState(0);
  const abortRef = useRef<AbortController | null>(null);
  const idRef = useRef(identity);
  const consentRef = useRef(consent);
  useEffect(() => {
    idRef.current = identity;
    consentRef.current = consent;
  }, [identity, consent]);

  useEffect(() => {
    saveMessages(identity.threadId, messages);
  }, [messages, identity.threadId]);

  useEffect(() => {
    if (cooldown <= 0) return;
    const t = setTimeout(() => setCooldown((c) => c - 1), 1000);
    return () => clearTimeout(t);
  }, [cooldown]);

  const setConsent = useCallback((v: boolean) => {
    saveConsent(v);
    setConsentState(v);
  }, []);

  const patch = useCallback((id: string, f: (m: ChatMessage) => ChatMessage) => {
    setMessages((ms) => ms.map((m) => (m.id === id ? f(m) : m)));
  }, []);

  const fail = useCallback((aid: string, err: unknown) => {
    const text = friendlyMessage(err);
    if (err instanceof ApiError && err.retryAfter) setCooldown(Math.min(err.retryAfter, 120));
    setMessages((ms) => {
      const target = ms.find((m) => m.id === aid);
      // drop an empty placeholder; keep partial text if some arrived
      const keep = target && target.text.length > 0;
      return ms.flatMap((m) => (m.id !== aid ? [m] : keep ? [{ ...m, streaming: false, error: text }] : [{ ...m, text: '', streaming: false, error: text }]));
    });
  }, []);

  const send = useCallback(async (text: string) => {
    const trimmed = text.trim();
    if (!trimmed || abortRef.current) return;
    setNotice(null);
    const aid = nid();
    setMessages((ms) => [...ms, { id: nid(), role: 'user', text: trimmed }, { id: aid, role: 'assistant', text: '', streaming: true }]);
    const ctl = new AbortController();
    abortRef.current = ctl;
    setBusy(true);
    setProgress('Reading your message');
    try {
      const { studentId, threadId } = idRef.current;
      for await (const ev of client.chat({ student_id: studentId, thread_id: threadId, message: trimmed, consent_stored: consentRef.current }, ctl.signal)) {
        if (ev.event === 'status') {
          setProgress(statusLabel(ev.data.node));
        } else if (ev.event === 'plan') {
          const early = ev.data;
          patch(aid, (m) => ({ ...m, early }));
        } else if (ev.event === 'token') {
          const piece = ev.data.text;
          patch(aid, (m) => ({ ...m, text: m.text + piece }));
        } else if (ev.event === 'final') {
          const fin = ev.data;
          patch(aid, (m) => ({ ...m, text: fin.message || m.text, final: fin, early: undefined, streaming: false }));
        } else if (ev.event === 'error') {
          fail(aid, new ApiError(500, ev.data.code, ev.data.message));
        }
      }
      patch(aid, (m) => ({ ...m, streaming: false }));
    } catch (e) {
      if (ctl.signal.aborted) patch(aid, (m) => ({ ...m, streaming: false, stopped: true }));
      else fail(aid, e);
    } finally {
      abortRef.current = null;
      setBusy(false);
      setProgress(null);
    }
  }, [client, patch, fail]);

  const stop = useCallback(() => abortRef.current?.abort(), []);

  const upload = useCallback(async (file: File) => {
    if (abortRef.current) return;
    setNotice(null);
    const aid = nid();
    setMessages((ms) => [...ms, { id: nid(), role: 'user', text: `Uploaded file: ${file.name}` }, { id: aid, role: 'assistant', text: '', streaming: true }]);
    const ctl = new AbortController();
    abortRef.current = ctl;
    setBusy(true);
    setProgress('Reading your file');
    try {
      const { studentId, threadId } = idRef.current;
      const fin = await client.upload(file, studentId, threadId, consentRef.current, ctl.signal);
      patch(aid, (m) => ({ ...m, text: fin.message, final: fin, streaming: false }));
    } catch (e) {
      if (ctl.signal.aborted) patch(aid, (m) => ({ ...m, streaming: false, stopped: true }));
      else fail(aid, e);
    } finally {
      abortRef.current = null;
      setBusy(false);
      setProgress(null);
    }
  }, [client, patch, fail]);

  const startNew = useCallback(() => {
    abortRef.current?.abort();
    try { localStorage.removeItem(`${STORE_KEY}.${idRef.current.threadId}`); } catch { /* ignore */ }
    setIdentity(newThread());
    setMessages([]);
    setNotice(null);
  }, []);

  const forgetMe = useCallback(async (): Promise<boolean> => {
    abortRef.current?.abort();
    try {
      await client.forget(idRef.current.studentId);
    } catch (e) {
      const busy = e instanceof ApiError && e.code === 'busy';
      setNotice(busy
        ? 'Your last message is still being answered, so your data was not deleted yet. Wait a few seconds for the reply to finish, then try again. Nothing was cleared on this device.'
        : `Could not delete your data: ${friendlyMessage(e)} Nothing was cleared on this device either, so you can try again.`);
      return false;
    }
    try { localStorage.removeItem(`${STORE_KEY}.${idRef.current.threadId}`); } catch { /* ignore */ }
    clearAll();
    setConsentState(false);
    setIdentity(loadIdentity());
    setMessages([]);
    setNotice('Done. Your profile, recommendations and conversations were deleted from the server and this device.');
    return true;
  }, [client]);

  const derived = useMemo(() => derivePlan(messages), [messages]);

  return { client, identity, consent, setConsent, messages, busy, progress, notice, setNotice, cooldown, send, stop, upload, startNew, forgetMe, ...derived };
}
