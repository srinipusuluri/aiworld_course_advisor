/** Anonymous identity kept in localStorage. All functions take a Storage so they are testable and survive blocked storage. */

const K = { student: 'aivu.student_id', thread: 'aivu.thread_id', consent: 'aivu.consent', theme: 'aivu-theme' } as const;

const UUID_RX = /^[0-9a-f]{8}-[0-9a-f]{4}-[1-8][0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$/i;
export const isUuid = (s: string | null | undefined): s is string => !!s && UUID_RX.test(s);

export interface Identity {
  studentId: string;
  threadId: string;
}

const memory = new Map<string, string>();

function get(s: Storage | null, k: string): string | null {
  try {
    return s ? s.getItem(k) : (memory.get(k) ?? null);
  } catch {
    return memory.get(k) ?? null;
  }
}
function set(s: Storage | null, k: string, v: string): void {
  memory.set(k, v);
  try {
    s?.setItem(k, v);
  } catch {
    /* storage blocked: memory fallback */
  }
}
function del(s: Storage | null, k: string): void {
  memory.delete(k);
  try {
    s?.removeItem(k);
  } catch {
    /* ignore */
  }
}

export function defaultStorage(): Storage | null {
  try {
    return typeof localStorage === 'undefined' ? null : localStorage;
  } catch {
    return null;
  }
}

export function loadIdentity(s: Storage | null = defaultStorage()): Identity {
  let studentId = get(s, K.student);
  if (!isUuid(studentId)) {
    studentId = crypto.randomUUID();
    set(s, K.student, studentId);
  }
  let threadId = get(s, K.thread);
  if (!isUuid(threadId)) {
    threadId = crypto.randomUUID();
    set(s, K.thread, threadId);
  }
  return { studentId, threadId };
}

/** New conversation: fresh thread, same student. */
export function newThread(s: Storage | null = defaultStorage()): Identity {
  const id = loadIdentity(s);
  const threadId = crypto.randomUUID();
  set(s, K.thread, threadId);
  return { studentId: id.studentId, threadId };
}

/** Forget me: wipe every key this app owns, including the saved transcript (theme preference is kept). */
export function clearAll(s: Storage | null = defaultStorage()): void {
  for (const k of [K.student, K.thread, K.consent]) del(s, k);
}

export function loadConsent(s: Storage | null = defaultStorage()): boolean {
  return get(s, K.consent) === 'true';
}
export function saveConsent(v: boolean, s: Storage | null = defaultStorage()): void {
  set(s, K.consent, v ? 'true' : 'false');
}

export const THEMES = ['light', 'dark', 'ocean', 'sunset'] as const;
export type ThemeName = (typeof THEMES)[number];
export const isTheme = (v: string | null): v is ThemeName => v !== null && (THEMES as readonly string[]).includes(v);

export function loadTheme(s: Storage | null = defaultStorage()): ThemeName | null {
  const v = get(s, K.theme);
  return isTheme(v) ? v : null;
}
export function saveTheme(v: ThemeName, s: Storage | null = defaultStorage()): void {
  set(s, K.theme, v);
}
