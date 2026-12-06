import { describe, expect, it } from 'vitest';
import { readEvents } from './client';
import { SseParser } from './sse';
import type { RawSseEvent } from './sse';
import { finalPayload } from '../test/fixtures';

function parse(chunks: string[]): RawSseEvent[] {
  const out: RawSseEvent[] = [];
  const p = new SseParser((e) => out.push(e));
  chunks.forEach((c) => p.push(c));
  p.flush();
  return out;
}

const stream = 'event: status\ndata: {"node":"router"}\n\nevent: token\ndata: {"text":"hi "}\n\nevent: done\ndata: {}\n\n';

describe('SseParser', () => {
  it('parses whole stream', () => {
    expect(parse([stream]).map((e) => e.event)).toEqual(['status', 'token', 'done']);
  });
  it('is identical when split at every possible byte boundary', () => {
    const whole = parse([stream]);
    for (let i = 1; i < stream.length; i++) expect(parse([stream.slice(0, i), stream.slice(i)])).toEqual(whole);
  });
  it('handles one char per chunk and CRLF split between chunks', () => {
    const crlf = stream.replace(/\n/g, '\r\n');
    expect(parse([...crlf])).toEqual(parse([stream]));
  });
  it('joins multi-line data, ignores comments, strips one leading space', () => {
    const r = parse([': keepalive\nevent: x\ndata: a\ndata:  b\n\n']);
    expect(r).toEqual([{ event: 'x', data: 'a\n b' }]);
  });
  it('flushes a last event without a trailing blank line', () => {
    expect(parse(['event: done\ndata: {}'])).toEqual([{ event: 'done', data: '{}' }]);
  });
  it('keeps multibyte characters intact through readEvents', async () => {
    const enc = new TextEncoder();
    const bytes = enc.encode(`event: token\ndata: {"text":"café ✓"}\n\nevent: done\ndata: {}\n\n`);
    const mid = bytes.indexOf(0xc3) + 1; // split inside the é
    const body = new ReadableStream<Uint8Array>({ start(c) { c.enqueue(bytes.slice(0, mid)); c.enqueue(bytes.slice(mid)); c.close(); } });
    const evs = [];
    for await (const e of readEvents(body)) evs.push(e);
    expect(evs[0]).toEqual({ event: 'token', data: { text: 'café ✓' } });
    expect(evs[1]?.event).toBe('done');
  });
  it('readEvents decodes a final payload and rejects a drifted one with a clear error', async () => {
    const enc = new TextEncoder();
    const mk = (obj: unknown) => new ReadableStream<Uint8Array>({ start(c) { c.enqueue(enc.encode(`event: final\ndata: ${JSON.stringify(obj)}\n\n`)); c.close(); } });
    const ok: string[] = [];
    for await (const e of readEvents(mk(finalPayload))) ok.push(e.event);
    expect(ok).toEqual(['final']);
    const bad = { ...finalPayload, recommendations: [{ name: 1 }] };
    await expect((async () => { for await (const e of readEvents(mk(bad))) void e; })()).rejects.toThrow(/recommendations\[0\]/);
  });
});

describe('plan event', () => {
  it('is decoded between status and final', async () => {
    const plan = { recommendations: finalPayload.recommendations, prerequisites: [], path: finalPayload.path };
    const text = `event: status\ndata: {"node":"plan_path"}\n\nevent: plan\ndata: ${JSON.stringify(plan)}\n\nevent: future_thing\ndata: {}\n\nevent: final\ndata: ${JSON.stringify(finalPayload)}\n\nevent: done\ndata: {}\n\n`;
    const bytes = new TextEncoder().encode(text);
    const body = new ReadableStream<Uint8Array>({ start(c) { c.enqueue(bytes); c.close(); } });
    const names: string[] = [];
    for await (const ev of readEvents(body)) names.push(ev.event);
    expect(names).toEqual(['status', 'plan', 'final', 'done']);
  });
});
