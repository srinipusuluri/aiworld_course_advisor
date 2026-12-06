import { memo, useMemo } from 'react';
import type { ChatMessage } from '../state/useAdvisor';
import { renderMarkdown } from '../lib/markdown';
import { Recommendations } from './Cards';

export const Message = memo(function Message({ msg }: { msg: ChatMessage }) {
  const html = useMemo(() => (msg.role === 'assistant' ? renderMarkdown(msg.text) : ''), [msg.role, msg.text]);
  if (msg.role === 'user') {
    return (
      <div className="msg user" data-testid="msg-user">
        <p>{msg.text}</p>
      </div>
    );
  }
  return (
    <div className="msg bot" data-testid="msg-bot">
      <img className="avatar" src="./favicon.png" alt="" width="32" height="32" />
      <div className="bubble">
        {msg.text && <div className="md" dangerouslySetInnerHTML={{ __html: html }} />}
        {msg.streaming && !msg.text && <span className="typing" aria-hidden="true"><i /><i /><i /></span>}
        {msg.stopped && <p className="stopped">Stopped. You can send another message.</p>}
        {msg.error && <p className="err" role="alert">{msg.error}</p>}
        {msg.final
          ? <Recommendations cards={msg.final.recommendations} prerequisites={msg.final.prerequisites} />
          : msg.early && <Recommendations cards={msg.early.recommendations} prerequisites={msg.early.prerequisites} />}
        {msg.final && !msg.final.guard.fallback && (msg.final.guard.unsupported_numbers?.length ?? 0) > 0 && (
          <p className="muted small" data-testid="unverified-numbers">Some figures in this reply could not be checked against the portal. Please rely on the program cards and the portal for durations.</p>
        )}
      </div>
    </div>
  );
});
