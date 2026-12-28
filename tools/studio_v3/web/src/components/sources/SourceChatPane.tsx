// 내 경험 화면 조각(SourceChatPane). 상태와 처리 함수는 SourcesSpace 가 갖고 있어요
import React, { useEffect, useRef, useState } from 'react';
import { Layers, RotateCcw, Send, Sparkles, Square } from 'lucide-react';
import { api } from '../../api';
import { messageProblem } from '../../utils/requestReview';
import { getActiveRunForScope, useResumedText } from '../../utils/bgRunsStore';
import { isCancelGuardElapsed, shouldSubmitChatKey } from '../../utils/chatInputGuard';
import { Activity } from '../motion/Activity';
import { RequestOverflow, type ShortcutReview } from '../RequestMaterialsPreview';
import { WaitNotice } from '../WaitNotice';
import { ReplyModel, ScopedAiPicker, useScopedAgent } from '../ScopedAiPicker';
import type { ChatMessage, SourceItem } from '../../types';
import type { PendingProposalItem, SourceSuggestionItem } from '../../types_proposals';
import { RichChatText, splitStreamingDraft } from '../../utils/text';
import { formatSaveError } from '../../utils/saveGuard';
import { BrokenAiReply, extractAiReplyIssue } from '../BrokenAiReply';
import { QUICK_STARTERS, SPLIT_ASK, SPLIT_MIN, INTERVIEW_START } from './constants';
import { SplitNote, SuggestionCards, splitNoteOf } from './SplitDrafts';
import { suggestionsIn } from './state/sourceChat';

interface Props {
  messages: ChatMessage[];
  streaming: boolean;
  bgRunning: boolean;
  preparingChat?: boolean;
  approvalWaiting?: boolean;
  activeSourceIdRef?: React.MutableRefObject<string | null>;
  markRunSettled: (rid?: string | null) => void;
  activeSource: SourceItem;
  setMessages: React.Dispatch<React.SetStateAction<ChatMessage[]>>;
  setPendingProposals: React.Dispatch<React.SetStateAction<PendingProposalItem[]>>;
  setNextChips: React.Dispatch<React.SetStateAction<string[]>>;
  onNotify: (msg: string, isErr?: boolean | undefined) => void;
  splitDrafts: PendingProposalItem[];
  sendChatMessage: (overrideMsg?: string | undefined, split?: boolean | undefined, origin?: 'home' | 'retry', excludeItems?: string[]) => Promise<void>;
  setChatInput: React.Dispatch<React.SetStateAction<string>>;
  streamView: { visible: string; buildingPatch: boolean; };
  statusNote: string;
  elapsedSec: number;
  lastRunSec: number | null;
  agentId: string;
  chatEndRef: React.RefObject<HTMLDivElement>;
  nextChips: string[];
  /** 가장 나중에 온 답의 다음 일과, 그 답의 번호 */
  suggestions: SourceSuggestionItem[];
  suggestionsFrom: string;
  onRunSuggestion: (prompt: string) => void;
  /** 분량이 넘쳐 멈춘 요청. 넘치지 않으면 비어 있다 */
  shortcutReview: ShortcutReview;
  chatInput: string;
  setRequestExclusions: React.Dispatch<React.SetStateAction<string[]>>;
  cancelReady: boolean;
  streamStartedAtRef: React.MutableRefObject<number>;
  runId: string | null;
}

export const SourceChatPane: React.FC<Props> = ({
  messages,
  streaming,
  bgRunning,
  preparingChat = false,
  approvalWaiting = false,
  activeSourceIdRef,
  markRunSettled,
  activeSource,
  setMessages,
  setPendingProposals,
  setNextChips,
  onNotify,
  splitDrafts,
  sendChatMessage,
  setChatInput,
  streamView,
  statusNote,
  elapsedSec,
  lastRunSec,
  agentId,
  chatEndRef,
  nextChips,
  suggestions,
  suggestionsFrom,
  onRunSuggestion,
  shortcutReview,
  chatInput,
  setRequestExclusions,
  cancelReady,
  streamStartedAtRef,
  runId,
}) => {
  const splitting = messages[messages.length - 1]?.text === SPLIT_ASK;
  const busy = streaming || bgRunning;
  const aiScope = `source:${activeSource.id}`;
  const effectiveAgent = useScopedAgent(aiScope, agentId);
  const resumed = !streaming && bgRunning ? getActiveRunForScope(aiScope) : null;
  const resumedView = splitStreamingDraft(useResumedText(resumed?.scope_key || '', resumed?.run_id || ''));
  const locked = busy || preparingChat;
  const [cancelling, setCancelling] = useState(false);
  const [resettingChat, setResettingChat] = useState(false);
  const mountedRef = useRef(true);
  useEffect(() => {
    mountedRef.current = true;
    return () => {
      mountedRef.current = false;
    };
  }, []);
  useEffect(() => {
    setCancelling(false);
    setResettingChat(false);
  }, [activeSource.id]);
  const showNext = !locked && !resettingChat && !shortcutReview.pending;
  const canSplit = splitDrafts.length === 0 && Array.from((activeSource.blocks?.raw_text || '').trim()).length >= SPLIT_MIN
    && !messages.some(splitNoteOf);
  const asked = new Set(messages.filter((m) => m.role === 'user').map((m) => (m.text || '').trim()));
  const lastCompEndRef = useRef(0);
  const overLimit = Boolean(messageProblem(chatInput));
  const inputRef = useRef<HTMLTextAreaElement>(null);

  return (
  <>
    {/* LEFT: 구조화된 채팅 */}
    <section className="split-left">
      <div className="pane-head">
        <strong>AI와 대화</strong>
        <div style={{ display: 'flex', alignItems: 'center', gap: 6 }}>
          {messages.length > 0 && !locked && (
            <button
              type="button"
              className="icon-btn fix4a-focus-btn"
              style={{ minWidth: 28, minHeight: 28 }}
              disabled={resettingChat}
              aria-busy={resettingChat}
              title="대화 기록 비우기 (오른쪽 카드는 그대로 유지돼요)"
              aria-label={resettingChat ? '대화 비우는 중' : '대화 초기화'}
              onClick={async () => {
                if (resettingChat) return;
                if (!window.confirm(`이 경험의 대화 기록만 새로 비울까요? 오른쪽 카드 내용은 그대로 유지돼요.${splitDrafts.length ? `\n아직 정하지 않은 나눈 카드 초안 ${splitDrafts.length}장은 함께 사라져요.` : ''}`)) return;
                const reqId = activeSource.id;
                setResettingChat(true);
                try {
                  await api.resetChat(`source:${reqId}`);
                  if (mountedRef.current && (!activeSourceIdRef || activeSourceIdRef.current === reqId)) {
                    setMessages([]);
                    setPendingProposals([]);
                    setNextChips([]);
                  }
                  onNotify('대화를 새로 시작해요.');
                } catch (e: any) {
                  onNotify(formatSaveError(e, '대화를 비우지 못했어요.'), true);
                } finally {
                  if (mountedRef.current && (!activeSourceIdRef || activeSourceIdRef.current === reqId)) {
                    setResettingChat(false);
                  }
                }
              }}
            >
              {resettingChat ? <Activity variant="icon" label="" /> : <RotateCcw size={13} aria-hidden="true" />}
            </button>
          )}
          <button
            type="button"
            className="btn sm accent fix3b-focusable"
            style={{ fontSize: 12, minHeight: 28 }}
            disabled={locked || resettingChat}
            aria-describedby="preserve-polish-hint"
            title="적어 둔 내 말투와 사실은 그대로 두고, 오탈자와 문장 흐름만 다듬은 AI 초안을 제안해요."
            onClick={() =>
              sendChatMessage(
                '지금 카드에 적은 문장의 오탈자와 흐름만 다듬어 초안으로 제안해 주세요. 제 표현과 말투는 그대로 살려 주세요.'
              )
            }
          >
            <Sparkles size={11} aria-hidden="true" /> 내 말 살려 다듬기
          </button>
        </div>
      </div>

      <p id="preserve-polish-hint" className="fix3b-sr-only">내 말투를 살려 오탈자와 문장 흐름만 다듬어요.</p>

      <div className="chat-scroll scroll-edge">
        {!messages.length && <div className="bubble ai">
          <strong style={{ display: 'block', marginBottom: 4 }}>{activeSource.kind === 'experience' ? '가장 먼저 떠오르는 장면이 있나요?' : '기억나는 만큼만 들려주세요.'}</strong>
          메모를 그대로 적어도 괜찮아요. 대화로 정리한 AI 초안은 ‘받기’를 눌러야 카드에 들어가요.
        </div>}

        {messages.length === 0 && !locked && (
          <div style={{ display: 'flex', flexWrap: 'wrap', gap: 6 }}>
            {(QUICK_STARTERS[activeSource.kind] || []).map((st, i) => (
              <button key={i} type="button" className="chip fix4a-focus-btn" onClick={() => setChatInput(st)}>
                {st}
              </button>
            ))}
          </div>
        )}

        {messages.map((m, mi) => {
          const replyIssue = m.role === 'assistant' ? extractAiReplyIssue(m.patches) : null;
          const trimmedText = (m.text || '').trim();
          const hasSourceCardPatch =
            m.role === 'assistant' &&
            Array.isArray(m.patches) &&
            m.patches.some((p) => p.kind === 'v3-source-card');
          const newCards = (m.patches || []).filter((p) => p.kind === 'v3-new-source').length;
          // 초안을 고르는 동안은 초안 묶음 위에 보이므로 여기에는 다 정한 뒤에만 둔다
          const noteHere = splitDrafts.some((d) => d.message_id === m.id) ? undefined : splitNoteOf(m);
          const splitNote = noteHere && { ...noteHere, suggestions: suggestionsIn(m).filter((s) => !asked.has(s.prompt)) };
          // 가장 나중에 온 제안은 입력칸 위에 보인다. 같은 단추를 두 번 두지 않게 여기서는 지난 답의 제안만 보인다
          const runHere = m.id === suggestionsFrom ? undefined : onRunSuggestion;
          // L-051: 빈 AI 말풍선은 렌더링하지 않음 (패치만 왔을 때는 짧은 안내 1줄로 대체)
          if (m.role === 'assistant' && !trimmedText && !replyIssue) {
            if (!hasSourceCardPatch && !newCards) return null;
            return (
              <div key={m.id} className="bubble ai" style={{ fontSize: 12.5, color: 'var(--soft)' }}>
                <ReplyModel message={m} />
                {newCards ? `원문을 카드 초안 ${newCards}장으로 나눴어요.` : '오른쪽 위에 경험 카드 AI 초안을 준비했어요.'}
                {splitNote && <SplitNote note={splitNote} onRunSuggestion={runHere} suggestionsOff={!showNext} />}
              </div>
            );
          }
          const prevUser = mi > 0 && messages[mi - 1]?.role === 'user' ? messages[mi - 1].text : '';
          return (
            <div key={m.id} className={`bubble ${m.role === 'user' ? 'user' : 'ai'}`}>
              {m.role === 'assistant' ? (
                <>
                  <ReplyModel message={m} />
                  {trimmedText && <RichChatText text={m.text} hideBrokenFenceFallback={Boolean(replyIssue)} />}
                  {splitNote && <SplitNote note={splitNote} onRunSuggestion={runHere} suggestionsOff={!showNext} />}
                  {replyIssue && (
                    <BrokenAiReply
                      issue={replyIssue}
                      fallbackRetryMessage={prevUser}
                      disabled={locked || resettingChat}
                      onRetry={(retryTxt, asked) => {
                        if (retryTxt) {
                          void sendChatMessage(
                            retryTxt,
                            Boolean(asked?.split_mode),
                            'retry',
                            Array.isArray(asked?.exclude_items) ? asked.exclude_items : undefined
                          );
                        }
                      }}
                      onRestoreToInput={(retryTxt, asked) => {
                        setChatInput(retryTxt);
                        if (Array.isArray(asked?.exclude_items)) setRequestExclusions(asked.exclude_items);
                        window.setTimeout(() => inputRef.current?.focus(), 20);
                      }}
                    />
                  )}
                </>
              ) : mi === 0 && m.text === INTERVIEW_START && activeSource.blocks.raw_text ? (
                <div className="source-chat-memo">
                  <span>카드에 적은 메모</span>
                  <div>{activeSource.blocks.raw_text}</div>
                  <details><summary>AI에게 부탁한 내용</summary>{m.text}</details>
                </div>
              ) : (
                m.text
              )}
            </div>
          );
        })}

        {streaming && (
          <div className="bubble ai">
            {streamView.visible ? (
              <>
                <RichChatText text={streamView.visible} />
                {streamView.buildingPatch ? (
                  <div style={{ marginTop: 8 }}>
                    <Activity label={splitting ? '카드마다 초안을 만드는 중' : '경험 카드 AI 초안을 정리하는 중'} />
                  </div>
                ) : <Activity label="답변을 이어 쓰는 중" />}
              </>
            ) : approvalWaiting ? (
              <div role="status" aria-live="polite" style={{ color: 'var(--mute)' }}>
                보내기 승인 창에서 확인을 기다리고 있어요.
              </div>
            ) : (
              <div style={{ display: 'flex', flexDirection: 'column', gap: 4, color: 'var(--mute)' }} role="status" aria-live="polite">
                <span style={{ display: 'inline-flex', alignItems: 'center', gap: 8 }}>
                  <Activity variant="icon" label="" />
                  <span className="thinking-shimmer">{statusNote || (splitting ? '원문을 읽고 카드로 나누는 중이에요…' : '적어 주신 경험을 읽고 있어요…')}</span>
                  {elapsedSec >= 5 && <span style={{ fontSize: 12, color: 'var(--mute)' }}>({elapsedSec}초)</span>}
                </span>
                <WaitNotice elapsedSec={elapsedSec} lastSeconds={lastRunSec} agentId={effectiveAgent} />
              </div>
            )}
          </div>
        )}
        {!streaming && bgRunning && (
          <div className="bubble ai">
            {resumedView.visible && <RichChatText text={resumedView.visible} hideBrokenFenceFallback />}
            <span role="status" style={{ display: 'inline-flex', alignItems: 'center', gap: 8, color: 'var(--mute)' }}>
              <Activity variant="icon" label="" />
              {resumedView.buildingPatch ? '경험 초안을 정리하고 있어요.' : resumed?.stage || '앞선 AI 요청이 뒤에서 진행 중이에요.'}
            </span>
            <span className="chat-composer-hint">
              {typeof resumed?.elapsed_sec === 'number' ? ` ${resumed.elapsed_sec}초 경과` : ''}
            </span>
          </div>
        )}
        <div ref={chatEndRef} />
      </div>

      {showNext && suggestions.length > 0 && (
        <div className="next-dock">
          <SuggestionCards title="AI 추가 제안 · 이런 것도 이어서 할까요?" items={suggestions} onRun={onRunSuggestion} />
        </div>
      )}
      {showNext && !chatInput && (messages.length > 0 || canSplit) && (
        <div className="chat-chips">
          {canSplit && (
            <button type="button" className="chip fix4a-focus-btn is-split" onClick={() => void sendChatMessage(SPLIT_ASK, true)}>
              <Layers size={14} aria-hidden="true" /> 전체 분리하기
            </button>
          )}
          {messages.length > 0 && <>
          <button type="button" className="chip fix4a-focus-btn" onClick={() => setChatInput('여기까지 제가 말한 사실만 정리해서 카드 초안으로 보여 주세요.')}>여기까지 정리하기</button>
          <button type="button" className="chip fix4a-focus-btn" onClick={() => setChatInput('제 이야기를 더 잘 이해하려면 어떤 점이 궁금한가요? 한 가지만 물어봐 주세요.')}>다음 질문 받기</button>
          </>}
        </div>
      )}
      {nextChips.length > 0 && !locked && (
        <div className="chat-chips">
          {nextChips.map((c, i) => (
            <button key={i} type="button" className="chip fix4a-focus-btn" onClick={() => setChatInput(c + ' ')}>
              ↳ {c}
            </button>
          ))}
        </div>
      )}

      {!locked && <RequestOverflow message={chatInput} review={shortcutReview} />}
      <div className="chat-composer">
        <label htmlFor="fix4a-source-chat-input" className="fix3b-sr-only">
          AI 대화 입력
        </label>
        <textarea
          key={activeSource.id}
          ref={inputRef}
          id="fix4a-source-chat-input"
          className="textarea"
          rows={2}
          placeholder="기억나는 대로 편하게 적어 보세요"
          value={chatInput}
          disabled={locked || resettingChat}
          onChange={(e) => setChatInput(e.target.value)}
          onCompositionEnd={() => {
            lastCompEndRef.current = Date.now();
          }}
          onKeyDown={(e) => {
            if (shouldSubmitChatKey(e, 'enter', lastCompEndRef.current)) {
              e.preventDefault();
              if (!overLimit) void sendChatMessage();
            }
          }}
        />
        <div className="chat-composer-actions">
          <span className="chat-composer-hint">Enter 전송 · Shift+Enter 줄바꿈</span>
          <div className="chat-composer-btns">
            <ScopedAiPicker scopeKey={aiScope} disabled={locked || resettingChat || cancelling || approvalWaiting} />
            {/* L-053: 전송 단추와 중단 단추의 자리를 분리해 더블클릭 취소 방지 */}
            {busy && (
              <button
                type="button"
                className="btn fix4a-focus-btn"
                disabled={cancelling || (!bgRunning && !cancelReady)}
                aria-busy={cancelling}
                title={bgRunning || cancelReady ? 'AI 응답을 중단해요' : '방금 보냈어요. 잠시 뒤 중단할 수 있어요'}
                onClick={() => {
                  if (cancelling) return;
                  if (!bgRunning && !approvalWaiting && (!cancelReady || !isCancelGuardElapsed(streamStartedAtRef.current))) return;
                  const reqId = activeSource.id;
                  const scope = `source:${reqId}`;
                  const targetRunId = runId || getActiveRunForScope(scope)?.run_id;
                  setCancelling(true);
                  void api.cancelStream(scope, targetRunId).finally(() => {
                    markRunSettled(targetRunId);
                    if (mountedRef.current && (!activeSourceIdRef || activeSourceIdRef.current === reqId)) {
                      setCancelling(false);
                    }
                  });
                }}
              >
                {cancelling ? (
                  <Activity variant="button" label="중단하는 중" />
                ) : (
                  <>
                    <Square size={11} aria-hidden="true" /> 중단
                  </>
                )}
              </button>
            )}
            <button
              type="button"
              className="btn solid fix4a-focus-btn"
              disabled={locked || resettingChat || overLimit || !chatInput.trim()}
              aria-busy={(busy || preparingChat) && !approvalWaiting}
              onClick={() => void sendChatMessage()}
            >
              {preparingChat ? (
                <Activity variant="button" label="보낼 준비 중" />
              ) : approvalWaiting ? (
                <>
                  <Send size={12} aria-hidden="true" /> 승인 기다리는 중
                </>
              ) : (
                <>
                  <Send size={12} aria-hidden="true" /> {busy ? '응답 중…' : '전송'}
                </>
              )}
            </button>
          </div>
        </div>
      </div>
    </section>
  </>
  );
};
