import type { ApiErrorBody } from './types';

export class ApiError extends Error {
  constructor(
    readonly status: number,
    readonly code: string,
    message: string,
    readonly retryAfter?: number,
  ) {
    super(message);
    this.name = 'ApiError';
  }
}

export function isApiErrorBody(v: unknown): v is ApiErrorBody {
  if (typeof v !== 'object' || v === null) return false;
  const e = (v as { error?: unknown }).error;
  if (typeof e !== 'object' || e === null) return false;
  const { code, message } = e as { code?: unknown; message?: unknown };
  return typeof code === 'string' && typeof message === 'string';
}

export function parseRetryAfter(h: string | null): number | undefined {
  if (!h) return undefined;
  const n = Number(h);
  return Number.isFinite(n) && n >= 0 ? Math.ceil(n) : undefined;
}

/** Builds an ApiError from a non-2xx response (JSON error body when present). */
export async function errorFromResponse(res: Response): Promise<ApiError> {
  let code = 'http_error';
  let message = `Request failed (${res.status})`;
  try {
    const body: unknown = await res.json();
    if (isApiErrorBody(body)) {
      code = body.error.code;
      message = body.error.message;
    }
  } catch {
    /* non-JSON body (e.g. proxy error page) */
  }
  return new ApiError(res.status, code, message, parseRetryAfter(res.headers.get('Retry-After')));
}

/** Friendly, actionable text for the UI. Never shows raw server messages for known codes. */
export function friendlyMessage(err: unknown): string {
  if (err instanceof ApiError) {
    switch (err.code) {
      case 'rate_limited_ip':
      case 'rate_limited_student':
        return err.retryAfter
          ? `You are sending messages a little fast. Please wait about ${err.retryAfter} second${err.retryAfter === 1 ? '' : 's'} and try again.`
          : 'You are sending messages a little fast. Please wait a moment and try again.';
      case 'turn_limit':
      case 'token_limit':
        return 'This conversation has reached its length limit. Start a new conversation to continue (your profile is kept if you opted in).';
      case 'busy':
        return 'The advisor is still answering your previous message. Please wait for it to finish.';
      case 'not_found':
        return 'That could not be found. It may already have been deleted.';
      case 'method_not_allowed':
        return 'The app and the advisor service are out of step (unsupported request). Please reload the page.';
      case 'message_too_long':
      case 'too_large':
        return 'That is too long. Please shorten it (messages up to about 12,000 characters; files up to 5 MB).';
      case 'unsupported_type':
        return 'That file type is not supported. Please upload a PDF, .txt or .md file.';
      case 'type_mismatch':
        return 'The file contents do not match its extension. Please upload a real PDF, .txt or .md file.';
      case 'encrypted':
        return 'That PDF is password-protected. Please export an unprotected copy and try again.';
      case 'no_text':
        return 'We could not find any text in that file (scanned image?). Try pasting the text instead.';
      case 'empty':
        return 'That file is empty.';
      case 'bad_pdf':
      case 'bad_text':
        return 'We could not read that file. Try a different export, or paste the text instead.';
      case 'forbidden':
        return 'This conversation belongs to a different session. Please start a new conversation.';
      case 'validation_error':
        return 'The request was not accepted. Please start a new conversation and try again.';
      case 'internal_error':
        return 'The advisor hit a problem. Please try again.';
      default:
    }
    if (err.status === 429) {
      return err.retryAfter
        ? `Too many requests. Please wait about ${err.retryAfter} second${err.retryAfter === 1 ? '' : 's'} and try again.`
        : 'Too many requests. Please wait a moment and try again.';
    }
    if (err.status === 404) return 'That could not be found.';
    if (err.status === 405) return 'The app and the advisor service are out of step (unsupported request). Please reload the page.';
    if (err.status === 409) return 'The advisor is still answering your previous message. Please wait.';
    if (err.status === 413) return 'That is too long. Please shorten it.';
    if (err.status === 422) return 'The request was not accepted. Please check your input.';
    if (err.status >= 500) return 'The advisor is having trouble right now. Please try again in a moment.';
    return err.message;
  }
  if (err instanceof Error && err.name === 'ContractError') {
    return `The advisor sent a response this app does not understand (${err.message}). Please report this.`;
  }
  if (err instanceof TypeError) return 'Cannot reach the advisor. Check your connection and try again.';
  return 'Something went wrong. Please try again.';
}
