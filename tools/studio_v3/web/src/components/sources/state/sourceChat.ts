import { notSent } from '../../../utils/materialPrivacy';
// 내 경험 화면의 처리 함수(sourceChat). 상태는 SourcesSpace 가 갖고 있어요
import type React from 'react';
import { draftAfterSend } from '../../../utils/chatInputGuard';
import { getRequestMaterials, streamAI, type StreamPayload } from '../../../api';
import { proposalsApi } from '../../../api_proposals';
import type { ChatMessage, SourceItem } from '../../../types';
import type { PendingProposalItem, SourceSuggestionItem } from '../../../types_proposals';
import { isEditingProposal } from '../../../utils/saveGuard';
import { hasSourceProposalChanges } from '../../../utils/sourceNumbersExtract';
import { extractAiReplyIssue, makeLocalIncompleteMessage } from '../../BrokenAiReply';

const SUGGESTION_MAX = 4;

/** 답 하나에 든 다음 일. 대화의 제안과 나누기의 제안을 함께 읽고 같은 부탁은 한 번만 둔다. */
export function suggestionsIn(message: Pick<ChatMessage, 'patches'>): SourceSuggestionItem[] {
  const found: SourceSuggestionItem[] = [];
  for (const patch of message.patches || []) {
    const items = patch?.kind === 'v3-source-suggestions' ? patch.data?.items
      : patch?.kind === 'v3-split-note' ? patch.data?.suggestions : null;
    if (!Array.isArray(items)) continue;
    for (const item of items) {
      const text = (v: unknown) => (typeof v === 'string' ? v.trim() : '');
      const [label, prompt, reason] = [text(item?.label), text(item?.prompt), text(item?.reason)];
      if (label && prompt && !found.some((x) => x.prompt === prompt)) found.push({ label, prompt, reason });
    }
  }
  return found.slice(0, SUGGESTION_MAX);
}

/** 대화에서 가장 나중에 온 다음 일. 이미 부탁한 것은 뺀다. from 은 그 답의 번호다. */
export function latestSuggestions(messages: ChatMessage[]): { from: string; items: SourceSuggestionItem[] } {
  const asked = new Set<string>();
  for (let i = messages.length - 1; i >= 0; i -= 1) {
    const m = messages[i];
    if (m.role === 'user') asked.add((m.text || '').trim());
    else {
      const items = suggestionsIn(m);
      if (items.length) return { from: m.id, items: items.filter((x) => !asked.has(x.prompt)) };
    }
  }
  return { from: '', items: [] };
}

/** AI가 '전체 분리'를 권한 제안은 보통 대화가 아니라 카드 나누기로 보낸다. */
export const asksToSplit = (prompt: string) => /전체\s*(?:를\s*)?분리/.test(prompt);

interface Args {
  activeSourceRef: React.MutableRefObject<SourceItem | null>;
  mountedRef: React.MutableRefObject<boolean>;
  activeSourceIdRef: React.MutableRefObject<string | null>;
  setPendingProposals: React.Dispatch<React.SetStateAction<PendingProposalItem[]>>;
  chatInputRef: React.MutableRefObject<string>;
  streamingRef: React.MutableRefObject<boolean>;
  streamingScopeRef: React.MutableRefObject<string | null>;
  bgRunningRef: React.MutableRefObject<boolean>;
  sendingLockRef: React.MutableRefObject<boolean>;
  preSendLockRef: React.MutableRefObject<boolean>;
  lockGenRef: React.MutableRefObject<number>;
  markRunSettled: (rid?: string | null) => void;
  agentId: string;
  requestExclusions: string[];
  setMobilePane: React.Dispatch<React.SetStateAction<"chat" | "card">>;
  shortcutReview: { pending: StreamPayload | null; confirm: (payload: StreamPayload) => Promise<string[] | null>; settle: (ids: string[] | null, requestKey?: string) => void; };
  streamGenRef: React.MutableRefObject<number>;
  setChatInput: React.Dispatch<React.SetStateAction<string>>;
  setRequestExclusions: React.Dispatch<React.SetStateAction<string[]>>;
  setNextChips: React.Dispatch<React.SetStateAction<string[]>>;
  setMessages: React.Dispatch<React.SetStateAction<ChatMessage[]>>;
  setStreaming: React.Dispatch<React.SetStateAction<boolean>>;
  setPreparingChat: React.Dispatch<React.SetStateAction<boolean>>;
  setApprovalWaiting: React.Dispatch<React.SetStateAction<boolean>>;
  setStreamDraft: React.Dispatch<React.SetStateAction<string>>;
  setStatusNote: React.Dispatch<React.SetStateAction<string>>;
  setRunId: React.Dispatch<React.SetStateAction<string | null>>;
  setLastRunSec: React.Dispatch<React.SetStateAction<number | null>>;
  onNotify: (msg: string, isErr?: boolean | undefined) => void;
  listPending: (sid: string) => Promise<PendingProposalItem[]>;
  saveFirst: () => Promise<boolean>;
}

export function sourceChat({
  activeSourceRef,
  mountedRef,
  activeSourceIdRef,
  setPendingProposals,
  chatInputRef,
  streamingRef,
  streamingScopeRef,
  bgRunningRef,
  sendingLockRef,
  preSendLockRef,
  lockGenRef,
  markRunSettled,
  agentId,
  requestExclusions,
  setMobilePane,
  shortcutReview,
  streamGenRef,
  setChatInput,
  setRequestExclusions,
  setNextChips,
  setMessages,
  setStreaming,
  setPreparingChat,
  setApprovalWaiting,
  setStreamDraft,
  setStatusNote,
  setRunId,
  setLastRunSec,
  onNotify,
  listPending,
  saveFirst,
}: Args) {
  const refreshPendingProposals = async (sid: string): Promise<{ added: number; splits: number; skippedEmpty: number }> => {
    try {
      const all = await listPending(sid);
      const curSrc = activeSourceRef.current;
      const kept: PendingProposalItem[] = [];
      let skippedEmpty = 0;

      for (const pp of all) {
        if (pp.kind === 'v3-source-card' && !isEditingProposal(pp.proposal_id) && !hasSourceProposalChanges(pp.data, curSrc)) {
          skippedEmpty += 1;
          proposalsApi
            .decide({
              scope_key: pp.scope_key,
              message_id: pp.message_id,
              proposal_id: pp.proposal_id,
              action: 'discard',
            })
            .catch(() => {});
          continue;
        }
        kept.push(pp);
      }

      if (mountedRef.current && activeSourceIdRef.current === sid) {
        setPendingProposals(kept);
      }
      const splits = kept.filter((pp) => pp.kind === 'v3-new-source').length;
      return { added: kept.length - splits, splits, skippedEmpty };
    } catch {
      return { added: 0, splits: 0, skippedEmpty: 0 };
    }
  };

  /** split: 답을 이 카드의 고침이 아니라 새 카드 여러 장의 초안으로 받는다('전체 분리 · 정리하기') */
  const sendChatMessage = async (overrideMsg?: string, split = false, origin?: 'home' | 'retry', excludeItems?: string[]) => {
    const src = activeSourceRef.current;
    const msg = (overrideMsg !== undefined ? overrideMsg : chatInputRef.current).trim();
    if (!src || !msg || streamingRef.current || bgRunningRef.current || sendingLockRef.current || preSendLockRef.current) return;
    preSendLockRef.current = true;
    const myLock = ++lockGenRef.current;
    const releasePreLock = () => {
      if (lockGenRef.current === myLock) {
        preSendLockRef.current = false;
        if (mountedRef.current) setPreparingChat(false);
      }
    };
    const releaseSendLock = () => {
      if (lockGenRef.current === myLock) {
        sendingLockRef.current = false;
        preSendLockRef.current = false;
        if (mountedRef.current) setPreparingChat(false);
      }
    };
    setPreparingChat(true);
    const reqSourceId = src.id;
    const initialExclusions = excludeItems ?? requestExclusions;
    if (excludeItems !== undefined) setRequestExclusions(excludeItems);
    const payload: StreamPayload = {
      mode: 'source_chat', scope_key: `source:${reqSourceId}`, source_id: reqSourceId,
      message: msg, agent: agentId, exclude_items: initialExclusions, ...(split ? { split_mode: true } : {}),
    };
    const blocked = () =>
      !mountedRef.current ||
      activeSourceIdRef.current !== reqSourceId ||
      streamingRef.current ||
      bgRunningRef.current ||
      sendingLockRef.current ||
      lockGenRef.current !== myLock;
    // 일반 대화도 화면에 보이는 최신 글을 기준으로 한다. 검사와 실행이 서로 다른 판을 읽지 않도록 한다.
    const saved = async () => {
      if (await saveFirst()) return true;
      onNotify(split
        ? '저장하지 못한 글이 있어 나누지 않았어요. 카드 위의 저장 안내를 먼저 확인해 주세요.'
        : '저장하지 못한 글이 있어 보내지 않았어요. 카드 위의 저장 안내를 먼저 확인해 주세요.', true);
      return false;
    };
    try {
      if (overrideMsg !== undefined) {
        if (!(await saved()) || blocked()) return;
        setMobilePane('chat');
        // 방금 적은 메모만 보내면 별도로 고를 항목이 없다. 첫 전송 승인은 streamAI가 그대로 받는다.
        let needsSelection = true;
        if (origin === 'home' && !split && !initialExclusions.length && !src.attachments.length) {
          try {
            const { request_items } = await getRequestMaterials(payload);
            needsSelection = !request_items.length || request_items.some(item => item.can_exclude);
          } catch {
            // 미리 보지 못했다면 평소의 자료 선택 창에서 다시 확인한다.
          }
          if (blocked()) return;
        }
        if (needsSelection) {
          // 확인 창이 열려 있는 동안 다른 단추를 누르면 기존 확인을 닫고 새 확인으로 교체할 수 있게 preSendLock 만 푼다
          releasePreLock();
          const reviewed = await shortcutReview.confirm(payload);
          if (!reviewed || blocked()) return;
          payload.exclude_items = reviewed;
          preSendLockRef.current = true;
          if (mountedRef.current && activeSourceIdRef.current === reqSourceId) setPreparingChat(true);
        }
        if (!(await saved()) || blocked()) return; // 보낼 것을 확인하는 사이에 더 고친 원문
      } else if (shortcutReview.pending || !(await saved()) || blocked()) {
        return;
      }
      sendingLockRef.current = true;
      preSendLockRef.current = false;
      setPreparingChat(false);
      const reqGen = ++streamGenRef.current;
      const isStale = () => !mountedRef.current || activeSourceIdRef.current !== reqSourceId || streamGenRef.current !== reqGen;
      const tempUserMsgId = `u-${Date.now()}-${Math.random().toString(36).slice(2, 6)}`;
      const localRetryOpts = {
        ...(split ? { split_mode: true } : {}),
        ...(payload.exclude_items?.length ? { exclude_items: payload.exclude_items } : {}),
      };
      const hasLocalRetryOpts = Object.keys(localRetryOpts).length > 0;
      if (overrideMsg === undefined) setChatInput(cur => draftAfterSend(cur, msg)); // 단추로 부탁할 때는 입력칸에 쓰던 말을 남긴다
      setRequestExclusions([]);
      setNextChips([]);
      setMessages((prev) => [...prev, { id: tempUserMsgId, role: 'user', text: msg }]);
      streamingScopeRef.current = payload.scope_key;
      setApprovalWaiting(false);
      setStreaming(true);
      streamingRef.current = true;
      let accStreamDraft = '';
      setStreamDraft('');
      setStatusNote('');
      setRunId(null);

      await streamAI(
        payload,
        {
          onApprovalWait: (waiting) => {
            if (isStale()) return;
            setApprovalWaiting(waiting);
          },
          onMeta: (m) => {
            if (isStale()) return;
            setApprovalWaiting(false);
            setRunId(m.run_id);
            setLastRunSec(m.last_seconds ?? null);
          },
          onDelta: (c) => {
            if (isStale()) return;
            setApprovalWaiting(false);
            setStatusNote('');
            accStreamDraft += c;
            setStreamDraft((p) => p + c);
          },
          onStatus: (m) => {
            if (isStale()) return;
            setStatusNote(m);
          },
          onReset: () => {
            if (isStale()) return;
            accStreamDraft = '';
            setStreamDraft('');
          },
          onDone: async (res) => {
            releaseSendLock();
            if (res.run_id) markRunSettled(res.run_id);
            if (streamGenRef.current === reqGen && streamingScopeRef.current === payload.scope_key) {
              streamingScopeRef.current = null;
            }
            if (isStale()) return;
            setApprovalWaiting(false);
            setStreaming(false);
            streamingRef.current = false;
            setRunId(null);
            setStreamDraft('');
            setStatusNote('');
            setMessages(res.chat.messages || []);
            const replyIssue = extractAiReplyIssue(res.patches);
            if (replyIssue || res.incomplete) {
              if (payload.exclude_items?.length) setRequestExclusions(payload.exclude_items);
              if (overrideMsg === undefined && !split) setChatInput((cur) => (cur ? cur : msg));
            }
            if (split) {
              const { splits } = await refreshPendingProposals(reqSourceId); // 일부만 깨진 답이면 나머지 초안은 와 있다
              if (isStale()) return;
              if (replyIssue) {
                onNotify(replyIssue.message, true);
              } else if (splits > 0) {
                setMobilePane('card');
                onNotify(`카드 초안 ${splits}장이 왔어요. 하나씩 보고 받기 · 고쳐서 받기 · 버리기를 골라 주세요.`);
              } else if ((res.patches || []).some((p) => p.kind === 'v3-new-source')) {
                onNotify('나눈 초안을 불러오지 못했어요. 이 카드를 닫았다 다시 열면 보여요.', true);
              }
              return;
            }
            if (replyIssue) return;
            if (origin === 'retry' && !res.incomplete) setChatInput(cur => draftAfterSend(cur, msg));
            const cardPatch = (res.patches || []).find((p) => p.kind === 'v3-source-card');
            if (cardPatch?.data) {
              if (Array.isArray(cardPatch.data.next_chips)) {
                setNextChips(cardPatch.data.next_chips.slice(0, 3));
              }
              const stat = await refreshPendingProposals(reqSourceId);
              if (!isStale()) {
                if (stat.skippedEmpty > 0 && stat.added === 0) {
                  onNotify('지금 카드와 달라진 내용이 없어 새 초안 카드를 만들지 않았어요.');
                } else if (stat.added > 0) {
                  setMobilePane('card');
                  if (stat.splits > 0) {
                    // 나눈 초안이 위에 있어 새 초안이 화면 밖에 온다. 엉뚱한 '받기'를 누르지 않게 데려온다
                    onNotify('이 카드를 고친 AI 초안이 나눈 카드 초안 아래에 도착했어요. 바뀐 내용을 보고 골라 주세요.');
                    window.setTimeout(() => {
                      const typing = document.activeElement?.matches('.source-card-pane :is(input, textarea, select)');
                      if (!typing) document.querySelector('.fix4a-prop-wrap')?.scrollIntoView({ block: 'start' });
                    }, 0);
                  } else {
                    onNotify('AI 초안이 도착했어요. 바뀐 내용을 보고 받기 · 고쳐서 받기 · 버리기를 골라 주세요.');
                  }
                }
              }
            }
          },
          onError: (err) => {
            releaseSendLock();
            if (err.run_id) markRunSettled(err.run_id);
            if (streamGenRef.current === reqGen && streamingScopeRef.current === payload.scope_key) {
              streamingScopeRef.current = null;
            }
            if (isStale()) return;
            setApprovalWaiting(false);
            setStreaming(false);
            streamingRef.current = false;
            setRunId(null);
            setStreamDraft('');
            setStatusNote('');
            if (payload.exclude_items?.length) setRequestExclusions(payload.exclude_items);
            if (split && (err.cancelled || err.code)) {
              // 보내지 않았거나 시작하기 전에 거절됐다. 부탁한 말을 입력칸에 두면 보통 대화로 나가므로 두지 않는다
              setMessages((prev) => prev.filter((m) => m.id !== tempUserMsgId));
              onNotify(err.approvalDeclined ? '보내지 않았어요.' : err.cancelled ? 'AI 응답을 중단했어요.' : err.message, !err.cancelled);
              if (err.code) void refreshPendingProposals(reqSourceId); // 다른 창에서 나눈 초안이 남아 있으면 여기에도 보인다
            } else if (err.approvalDeclined) {
              setMessages((prev) => prev.filter((m) => m.id !== tempUserMsgId));
              if (overrideMsg === undefined) setChatInput((cur) => (cur ? cur : msg));
              onNotify('보내지 않았어요.');
            } else if (err.cancelled) {
              if (overrideMsg === undefined) setChatInput((cur) => (cur ? cur : msg));
              onNotify('AI 응답을 중단했어요.');
            } else if (notSent(err.code)) {
              setMessages((prev) => prev.filter((m) => m.id !== tempUserMsgId));
              if (overrideMsg === undefined) setChatInput((cur) => (cur ? cur : msg));
              onNotify(err.message || '앞선 AI 요청이 아직 진행 중이에요.', true);
            } else {
              if (overrideMsg === undefined && !split) {
                setChatInput((cur) => (cur ? cur : msg));
              }
              if (err.chat?.messages) {
                setMessages(err.chat.messages);
              } else {
                setMessages((prev) => [...prev, makeLocalIncompleteMessage(msg, accStreamDraft, err.message, hasLocalRetryOpts ? localRetryOpts : undefined)]);
              }
              onNotify(err.message || 'AI가 답을 끝내지 못했어요.', true);
            }
          },
        }
      );
    } finally {
      if (lockGenRef.current === myLock && streamingScopeRef.current === payload.scope_key) {
        streamingScopeRef.current = null;
      }
      releaseSendLock();
    }
  };

  return { sendChatMessage, refreshPendingProposals };
}
