/** Incremental Server-Sent-Events parser. Feed decoded text in arbitrary chunks; complete events are emitted. */

export interface RawSseEvent {
  event: string;
  data: string;
}

export class SseParser {
  private buf = '';
  private event = '';
  private data: string[] = [];

  constructor(private readonly onEvent: (e: RawSseEvent) => void) {}

  push(chunk: string): void {
    this.buf += chunk;
    // Lines end with \n, \r\n or \r. A trailing \r may be half of \r\n, so keep it buffered until more arrives.
    let idx: number;
    while ((idx = this.nextBreak()) >= 0) {
      const line = this.buf.slice(0, idx);
      const ch = this.buf[idx];
      const skip = ch === '\r' && this.buf[idx + 1] === '\n' ? 2 : 1;
      this.buf = this.buf.slice(idx + skip);
      this.line(line);
    }
  }

  /** Call at end of stream; dispatches a final event that lacked its blank-line terminator. */
  flush(): void {
    if (this.buf.length > 0) {
      const line = this.buf.replace(/\r$/, '');
      this.buf = '';
      this.line(line);
    }
    this.dispatch();
  }

  private nextBreak(): number {
    for (let i = 0; i < this.buf.length; i++) {
      const c = this.buf[i];
      if (c === '\n') return i;
      if (c === '\r') {
        if (i === this.buf.length - 1) return -1; // wait: might be \r\n split across chunks
        return i;
      }
    }
    return -1;
  }

  private line(line: string): void {
    if (line === '') return this.dispatch();
    if (line.startsWith(':')) return; // comment / keep-alive
    const colon = line.indexOf(':');
    const field = colon < 0 ? line : line.slice(0, colon);
    let value = colon < 0 ? '' : line.slice(colon + 1);
    if (value.startsWith(' ')) value = value.slice(1);
    if (field === 'event') this.event = value;
    else if (field === 'data') this.data.push(value);
  }

  private dispatch(): void {
    if (this.data.length === 0 && this.event === '') return;
    const e = { event: this.event || 'message', data: this.data.join('\n') };
    this.event = '';
    this.data = [];
    this.onEvent(e);
  }
}
