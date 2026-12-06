import { ApiError, errorFromResponse } from './errors';
import { parseFinal, parseForget, parseGraph, parsePlan, parseStatus, parseStreamError, parseToken } from './guards';
import { SseParser } from './sse';
import type { ChatEvent, ChatRequest, FinalPayload, ForgetResult, StudentGraph } from './types';

export const MAX_UPLOAD_BYTES = 5 * 1024 * 1024;
export const ALLOWED_UPLOAD_EXT = ['pdf', 'txt', 'md'] as const;

/** Client-side pre-check. Returns an error message, or null when the file looks acceptable. */
export function checkUpload(file: { name: string; size: number }): string | null {
  const ext = file.name.split('.').pop()?.toLowerCase() ?? '';
  if (!(ALLOWED_UPLOAD_EXT as readonly string[]).includes(ext)) return 'Please choose a PDF, .txt or .md file.';
  if (file.size === 0) return 'That file is empty.';
  if (file.size > MAX_UPLOAD_BYTES) return 'That file is larger than 5 MB.';
  return null;
}

function decodeEvent(event: string, data: string): ChatEvent | null {
  let json: unknown = {};
  if (data !== '') {
    try {
      json = JSON.parse(data);
    } catch {
      throw new ApiError(0, 'bad_stream', 'The advisor sent a malformed stream event.');
    }
  }
  switch (event) {
    case 'status': return { event, data: parseStatus(json) };
    case 'plan': return { event, data: parsePlan(json) };
    case 'token': return { event, data: parseToken(json) };
    case 'final': return { event, data: parseFinal(json) };
    case 'error': return { event, data: parseStreamError(json) };
    case 'done': return { event, data: {} };
    default: return null; // unknown events are ignored (forward compatible)
  }
}

/** Reads an SSE response body into typed events. Exported for tests. */
export async function* readEvents(body: ReadableStream<Uint8Array>): AsyncGenerator<ChatEvent> {
  const reader = body.getReader();
  const decoder = new TextDecoder();
  const queue: ChatEvent[] = [];
  let failure: unknown;
  const parser = new SseParser((raw) => {
    try {
      const ev = decodeEvent(raw.event, raw.data);
      if (ev) queue.push(ev);
    } catch (e) {
      failure ??= e;
    }
  });
  try {
    for (;;) {
      const { done, value } = await reader.read();
      if (done) {
        parser.push(decoder.decode());
        parser.flush();
      } else {
        parser.push(decoder.decode(value, { stream: true }));
      }
      while (queue.length) yield queue.shift() as ChatEvent;
      if (failure) throw failure;
      if (done) return;
    }
  } finally {
    reader.cancel().catch(() => undefined);
  }
}

export class AdvisorClient {
  constructor(private readonly base: string, private readonly fetchFn: typeof fetch = (...a) => fetch(...a)) {}

  private url(p: string): string {
    return `${this.base}${p}`;
  }

  /** POST /chat. Throws ApiError for pre-stream HTTP errors. Abort via `signal`. */
  async *chat(req: ChatRequest, signal?: AbortSignal): AsyncGenerator<ChatEvent> {
    const res = await this.fetchFn(this.url('/chat'), {
      method: 'POST',
      headers: { 'Content-Type': 'application/json', Accept: 'text/event-stream' },
      body: JSON.stringify(req),
      signal,
    });
    if (!res.ok) throw await errorFromResponse(res);
    if (!res.body) throw new ApiError(0, 'no_stream', 'The browser could not read the response stream.');
    yield* readEvents(res.body);
  }

  async upload(file: File, studentId: string, threadId: string, consentStored: boolean, signal?: AbortSignal): Promise<FinalPayload> {
    const problem = checkUpload(file);
    if (problem) throw new ApiError(0, 'client_validation', problem);
    const fd = new FormData();
    fd.append('file', file);
    fd.append('student_id', studentId);
    fd.append('thread_id', threadId);
    fd.append('consent_stored', consentStored ? 'true' : 'false');
    const res = await this.fetchFn(this.url('/profile/upload'), { method: 'POST', body: fd, signal });
    if (!res.ok) throw await errorFromResponse(res);
    return parseFinal(await res.json());
  }

  async graph(studentId: string, threadId?: string, signal?: AbortSignal): Promise<StudentGraph> {
    const q = threadId ? `?thread_id=${encodeURIComponent(threadId)}` : '';
    const res = await this.fetchFn(this.url(`/student/${encodeURIComponent(studentId)}/graph${q}`), { signal });
    if (!res.ok) throw await errorFromResponse(res);
    return parseGraph(await res.json());
  }

  async forget(studentId: string): Promise<ForgetResult> {
    const res = await this.fetchFn(this.url(`/student/${encodeURIComponent(studentId)}`), { method: 'DELETE' });
    if (!res.ok) throw await errorFromResponse(res);
    return parseForget(await res.json());
  }
}
