import { beforeEach, describe, expect, it } from 'vitest';
import { clearAll, isUuid, loadConsent, loadIdentity, newThread, saveConsent } from './identity';

describe('identity storage', () => {
  beforeEach(() => { localStorage.clear(); clearAll(null); });

  it('creates UUIDs once and keeps them', () => {
    const a = loadIdentity(localStorage);
    expect(isUuid(a.studentId) && isUuid(a.threadId)).toBe(true);
    expect(loadIdentity(localStorage)).toEqual(a);
    expect(localStorage.getItem('aivu.student_id')).toBe(a.studentId);
  });
  it('replaces corrupted values', () => {
    localStorage.setItem('aivu.student_id', 'nope');
    expect(isUuid(loadIdentity(localStorage).studentId)).toBe(true);
  });
  it('newThread keeps the student and changes the thread', () => {
    const a = loadIdentity(localStorage);
    const b = newThread(localStorage);
    expect(b.studentId).toBe(a.studentId);
    expect(b.threadId).not.toBe(a.threadId);
    expect(loadIdentity(localStorage)).toEqual(b);
  });
  it('clearAll wipes ids and consent; consent defaults to off', () => {
    expect(loadConsent(localStorage)).toBe(false);
    saveConsent(true, localStorage);
    expect(loadConsent(localStorage)).toBe(true);
    const a = loadIdentity(localStorage);
    clearAll(localStorage);
    expect(localStorage.getItem('aivu.student_id')).toBeNull();
    expect(loadConsent(localStorage)).toBe(false);
    expect(loadIdentity(localStorage).studentId).not.toBe(a.studentId);
  });
  it('works when storage throws (blocked)', () => {
    const bad = { getItem() { throw new Error('x'); }, setItem() { throw new Error('x'); }, removeItem() { throw new Error('x'); } } as unknown as Storage;
    const a = loadIdentity(bad);
    expect(loadIdentity(bad)).toEqual(a);
  });
});
