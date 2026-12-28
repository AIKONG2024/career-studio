import React, { useState } from 'react';
import { AlertTriangle, ChevronDown, ChevronRight, RotateCcw } from 'lucide-react';
import type { ChatMessage, ChatPatch } from '../types';
import { hasShortcutModeOpts } from '../utils/streamAbortStore';

export interface AiReplyIssue {
  kind: 'v3-incomplete-reply' | 'v3-broken-patch';
  message: string;
  detail?: string;
  rawText?: string;
  plainDraft?: boolean;
  retryMessage?: string;
  asked?: Record<string, any>; // 단추로 부탁한 방식. 다시 부탁할 때 함께 보내요
}

export function extractAiReplyIssue(patches?: ChatPatch[] | null): AiReplyIssue | null {
  if (!Array.isArray(patches) || patches.length === 0) return null;
  const inc = patches.find((p) => p?.kind === 'v3-incomplete-reply');
  if (inc) {
    const d = inc.data || {};
    return {
      kind: 'v3-incomplete-reply',
      message: d.message || 'AI가 답을 끝내지 못했어요.',
      detail: d.detail || '',
      rawText: String(d.partial_text || '').trim(),
      retryMessage: String(d.retry_message || '').trim(),
      asked: d.retry_opts,
    };
  }
  const brk = patches.find((p) => p?.kind === 'v3-broken-patch');
  if (brk) {
    const d = brk.data || {};
    return {
      kind: 'v3-broken-patch',
      message: d.message || '초안의 모양이 깨져서 카드로 만들지 못했어요.',
      detail: d.detail || '',
      rawText: String(d.raw_text || '').trim(),
      plainDraft: d.reason === 'plain_draft',
      retryMessage: String(d.retry_message || '').trim(),
      asked: d.retry_opts,
    };
  }
  return null;
}

export function makeLocalIncompleteMessage(
  retryMessage: string,
  partialText: string,
  detail?: string,
  asked?: Record<string, any>
): ChatMessage {
  return {
    id: `inc-${Date.now()}`,
    role: 'assistant',
    text: '',
    patches: [
      {
        kind: 'v3-incomplete-reply',
        data: {
          reason: 'error',
          message: 'AI가 답을 끝내지 못했어요.',
          detail: detail || '',
          partial_text: (partialText || '').trim(),
          retry_message: (retryMessage || '').trim(),
          ...(asked ? { retry_opts: asked } : {}),
        },
      },
    ],
  };
}

interface Props {
  issue: AiReplyIssue;
  onRetry?: (retryMsg: string, asked?: Record<string, any>) => void;
  onRestoreToInput?: (retryMsg: string, asked?: Record<string, any>) => void;
  fallbackRetryMessage?: string;
  disabled?: boolean;
}

export const BrokenAiReply: React.FC<Props> = ({
  issue,
  onRetry,
  onRestoreToInput,
  fallbackRetryMessage = '',
  disabled = false,
}) => {
  const [expanded, setExpanded] = useState(false);
  const isIncomplete = issue.kind === 'v3-incomplete-reply';
  const heading = isIncomplete
    ? 'AI가 답을 끝내지 못했어요'
    : issue.message || '초안의 모양이 깨져서 카드로 만들지 못했어요';
  const toggleLabel = isIncomplete
    ? expanded
      ? '끊긴 답 접기'
      : '끊긴 답 보기'
    : expanded
    ? '받은 글 접기'
    : '받은 글 보기';
  const retryText = issue.retryMessage || fallbackRetryMessage;

  return (
    <div
      role="alert"
      data-testid={isIncomplete ? 'ai-incomplete-reply' : 'ai-broken-patch'}
      style={{
        border: '1.5px solid var(--bad)',
        background: 'var(--bad-soft)',
        borderRadius: 8,
        padding: '10px 12px',
        marginTop: 6,
        display: 'flex',
        flexDirection: 'column',
        gap: 7,
      }}
    >
      <div style={{ display: 'flex', alignItems: 'flex-start', gap: 7 }}>
        <AlertTriangle size={15} style={{ color: 'var(--bad, #c62828)', flexShrink: 0, marginTop: 2 }} aria-hidden="true" />
        <div style={{ flex: 1, minWidth: 0 }}>
          <div style={{ display: 'flex', alignItems: 'center', gap: 6, flexWrap: 'wrap' }}>
            <strong style={{ fontSize: '0.9rem', color: 'var(--bad, #c62828)' }}>{heading}</strong>
            {isIncomplete && issue.rawText && (
              <span className="pill" style={{ fontSize: 'max(12px, 0.8rem)', borderColor: 'var(--bad, #c62828)', color: 'var(--bad, #c62828)' }}>
                끊긴 답
              </span>
            )}
          </div>
          <div style={{ fontSize: 'max(12px, 0.82rem)', color: 'var(--ink)', marginTop: 2, lineHeight: 1.45 }}>
            {isIncomplete
              ? issue.rawText
                ? '중간에 응답이 멈춰 정상 답으로 넣지 않았어요. 쓰던 글은 그대로 남아 있어요.'
                : '빈 응답이 왔거나 중간에 멈췄어요. 쓰던 글은 그대로 남아 있어요.'
              : '받은 글은 버리지 않고 아래에 접어 두었어요. 쓰던 글은 그대로 남아 있어요.'}
          </div>
          {issue.detail && (
            <div style={{ fontSize: 'max(12px, 0.8rem)', color: 'var(--mute)', marginTop: 2 }}>
              {issue.detail}
            </div>
          )}
        </div>
      </div>

      <div style={{ display: 'flex', alignItems: 'center', gap: 7, flexWrap: 'wrap' }}>
        {onRetry && (
          <button
            type="button"
            className="btn sm solid"
            disabled={disabled || !retryText}
            onClick={() => onRetry(retryText, issue.asked)}
          >
            <RotateCcw size={12} /> {issue.plainDraft ? '카드로 다시 부탁하기' : '다시 부탁하기'}
          </button>
        )}
        {onRestoreToInput && retryText && !hasShortcutModeOpts(issue.asked) && (
          <button
            type="button"
            className="btn sm"
            disabled={disabled}
            onClick={() => onRestoreToInput(retryText, issue.asked)}
          >
            입력칸에 불러오기
          </button>
        )}
        {issue.rawText && (
          <button
            type="button"
            className="btn sm"
            aria-expanded={expanded}
            onClick={() => setExpanded((v) => !v)}
          >
            {expanded ? <ChevronDown size={12} /> : <ChevronRight size={12} />}
            {toggleLabel}
          </button>
        )}
      </div>

      {expanded && issue.rawText && (
        <div
          style={{
            padding: '8px 10px',
            borderRadius: 6,
            border: '1px solid var(--line)',
            background: 'var(--bg)',
            fontSize: 'max(12px, 0.8rem)',
            lineHeight: 1.5,
            whiteSpace: 'pre-wrap',
            wordBreak: 'break-word',
            maxHeight: 220,
            overflowY: 'auto',
            color: 'var(--ink)',
          }}
        >
          {issue.rawText}
        </div>
      )}
    </div>
  );
};
