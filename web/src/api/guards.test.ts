import { describe, expect, it } from 'vitest';
import { ContractError, parseCard, parseFinal, parseGraph } from './guards';
import { ApiError, errorFromResponse, friendlyMessage } from './errors';
import { checkUpload } from './client';
import { card, finalPayload } from '../test/fixtures';

describe('parseFinal', () => {
  it('accepts a valid payload', () => {
    expect(parseFinal(JSON.parse(JSON.stringify(finalPayload))).path?.steps).toHaveLength(1);
  });
  it('accepts nulls for path / estimated_weeks / portal_weeks', () => {
    const v = { ...finalPayload, path: null, phase: 'intake', recommendations: [{ ...card, estimated_weeks: null, portal_weeks: null }] };
    const f = parseFinal(v);
    expect(f.path).toBeNull();
    expect(f.recommendations[0]?.estimated_weeks).toBeNull();
  });
  it('names the path of a wrong field', () => {
    const v = { ...finalPayload, profile: { ...finalPayload.profile, skills: 'python' } };
    expect(() => parseFinal(v)).toThrow(ContractError);
    expect(() => parseFinal(v)).toThrow(/final\.profile\.skills.*array.*string/);
  });
  it('rejects a non-object and an unknown intent', () => {
    expect(() => parseFinal(null)).toThrow(/final/);
    expect(() => parseFinal({ ...finalPayload, intent: 'wat' })).toThrow(/final\.intent/);
  });
  it('rejects bad card kind and portal_weeks length', () => {
    expect(() => parseCard({ ...card, kind: 'x' })).toThrow(/kind/);
    expect(() => parseCard({ ...card, portal_weeks: [1] })).toThrow(/portal_weeks/);
  });
});

describe('parseGraph', () => {
  it('validates nodes and edges', () => {
    const g = parseGraph({ student_id: 's', nodes: [{ id: 'a', type: 'Student', label: 'You' }], edges: [{ source: 'a', target: 'a', type: 'RECOMMENDED', order: 1 }] });
    expect(g.edges[0]?.order).toBe(1);
    expect(() => parseGraph({ student_id: 's', nodes: [{ id: 'a', type: 'Alien', label: 'x' }], edges: [] })).toThrow(/type/);
  });
});

describe('errors', () => {
  it('parses {error:{code,message}} and Retry-After on 429', async () => {
    const res = new Response(JSON.stringify({ error: { code: 'rate_limited_ip', message: 'slow' } }), { status: 429, headers: { 'Retry-After': '7' } });
    const e = await errorFromResponse(res);
    expect(e).toMatchObject({ status: 429, code: 'rate_limited_ip', retryAfter: 7 });
    expect(friendlyMessage(e)).toMatch(/7 seconds/);
  });
  it('falls back on non-JSON bodies', async () => {
    const e = await errorFromResponse(new Response('<html>bad gateway</html>', { status: 502 }));
    expect(e.status).toBe(502);
    expect(friendlyMessage(e)).toMatch(/trouble/);
  });
  it('friendly text for 409 / 413 / 422', () => {
    expect(friendlyMessage(new ApiError(409, 'busy', 'x'))).toMatch(/still answering/);
    expect(friendlyMessage(new ApiError(413, 'message_too_long', 'x'))).toMatch(/too long/);
    expect(friendlyMessage(new ApiError(422, 'validation_error', 'x'))).toMatch(/not accepted/);
    expect(friendlyMessage(new ApiError(429, 'turn_limit', 'x'))).toMatch(/new conversation/i);
    expect(friendlyMessage(new TypeError('fetch failed'))).toMatch(/Cannot reach/);
  });
});

describe('checkUpload', () => {
  it('checks type and size', () => {
    expect(checkUpload({ name: 'cv.pdf', size: 1000 })).toBeNull();
    expect(checkUpload({ name: 'cv.PDF', size: 1000 })).toBeNull();
    expect(checkUpload({ name: 'cv.docx', size: 1000 })).toMatch(/PDF/);
    expect(checkUpload({ name: 'cv.txt', size: 6 * 1024 * 1024 })).toMatch(/5 MB/);
    expect(checkUpload({ name: 'cv.md', size: 0 })).toMatch(/empty/);
  });
});
