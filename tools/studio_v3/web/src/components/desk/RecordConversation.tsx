import { notSent } from '../../utils/materialPrivacy';
import { useCallback, useEffect, useRef, useState } from 'react';
import { ArrowUp, MessageSquareText, Square } from 'lucide-react';
import { api, streamAI, type StreamPayload } from '../../api';
import { proposalsApi } from '../../api_proposals';
import type { ChatMessage } from '../../types';
import type { PendingProposalItem, ProposalAction } from '../../types_proposals';
import { getActiveRunForScope, useResumedText, onBgRunFinished, useScopeRunning, useViewingScope } from '../../utils/bgRunsStore';
import { getChatDraft, isReadingDraft, saveChatDraft } from '../../utils/chatDraftStore';
import { CANCEL_READY_DELAY_MS, isCancelGuardElapsed, shouldSubmitChatKey } from '../../utils/chatInputGuard';
import { messageProblem } from '../../utils/requestReview';
import { splitStreamingDraft } from '../../utils/text';
import { confirmAndFlushBeforeLeave, registerSaveGuard } from '../../utils/saveGuard';
import { BrokenAiReply, extractAiReplyIssue, makeLocalIncompleteMessage } from '../BrokenAiReply';
import { RequestOverflow, isOverflow, useShortcutReview } from '../RequestMaterialsPreview';
import { ReplyModel, ScopedAiPicker } from '../ScopedAiPicker';
import type { RecordContent, RecordKind } from '../records/recordPure';
import { Activity } from '../motion/Activity';
import { RecordDraftCard } from './RecordDraftCard';
import type { DeskProps } from './DocumentDesk';
import type { useRecordDraft } from './useRecordDraft';

type Props = DeskProps & { kind: RecordKind; draft: ReturnType<typeof useRecordDraft>;
  viewing: boolean; prompt: {text: string} | null; title: string; deciding: boolean; setDeciding: (v: boolean) => void;
  onDraftApplied?: (content: RecordContent) => void };
export function RecordConversation({ agentId, target, sources, onNotify, onReload, onLinkSources, kind, title, viewing, prompt, draft, deciding, setDeciding, onDraftApplied }: Props) {
  const output = draft.saved;
  const aiScope = `target:${target.id}`;
  const scope = `${aiScope}:${output.id}`;
  useViewingScope(viewing ? scope : '');
  const [initializedScope, setInitializedScope] = useState('');
  const initializing = initializedScope !== scope;
  const [input, setInputState] = useState(() => getChatDraft(scope));
  const [review, setReview] = useState(() => isReadingDraft(scope));
  const area = useRef<HTMLTextAreaElement>(null);
  const chat = useRef<HTMLDivElement>(null);
  const [messages, setMessages] = useState<ChatMessage[]>([]);
  const [pending, setPending] = useState<PendingProposalItem[]>([]);
  const [excluded, exclude] = useState<string[]>([]);
  const overLimit = Boolean(messageProblem(input));
  const overflow = useShortcutReview(scope);
  const [sending, setSending] = useState(false);
  const [cancelling, setCancelling] = useState(false);
  const cancelLock = useRef(false);
  const streamStarted = useRef(false);
  const [cancelReady, setCancelReady] = useState(false);
  const [progress, setProgress] = useState('');
  const [approvalWaiting, setApprovalWaiting] = useState(false);
  const [partial, setPartial] = useState('');
  const [failure, setFailure] = useState('');
  const id = useRef('');
  const mountedRef = useRef(true);
  const scopeRef = useRef(scope);
  scopeRef.current = scope;
  const inputRef = useRef(input);
  inputRef.current = input;
  const streamGenRef = useRef(0);
  const sendingLockRef = useRef(false);
  const lockGenRef = useRef(0);
  const startedAtRef = useRef(0);
  const lastCompEndRef = useRef(0);
  const decidingLockRef = useRef(false);
  const settledRunIdsRef = useRef<Set<string>>(new Set());
  const [, setSettledTick] = useState(0);
  const markRunSettled = useCallback((rid?: string | null) => {
    if (!rid) return;
    if (!settledRunIdsRef.current.has(rid)) {
      settledRunIdsRef.current.add(rid);
      setSettledTick((n) => n + 1);
    }
  }, []);
  const runningRaw = useScopeRunning(scope);
  const activeBgRun = runningRaw ? getActiveRunForScope(scope) : null;
  const running = Boolean(activeBgRun && !settledRunIdsRef.current.has(activeBgRun.run_id));
  const runningRef = useRef(running);
  runningRef.current = running;
  const decidingRef = useRef(deciding);
  decidingRef.current = deciding;
  const busy = running || sending || deciding || cancelling;
  const readSeq = useRef(0);
  const setInput = useCallback((next: React.SetStateAction<string>, firstRead = isReadingDraft(scopeRef.current)) => {
    const val = typeof next === 'function' ? next(inputRef.current) : next;
    const reading = Boolean(val.trim()) && (firstRead || /^첫인상 확인\s*\n/u.test(val.trimStart()));
    inputRef.current = val;
    setInputState(val);
    setReview(reading);
    saveChatDraft(scopeRef.current, val, reading);
  }, []);
  useEffect(() => {
    mountedRef.current = true;
    return () => { mountedRef.current = false; };
  }, []);
  const load = useCallback(async () => {
    const seq = ++readSeq.current;
    const reqScope = scope;
    try {
      const [history, drafts] = await Promise.all([api.getChat(reqScope), proposalsApi.listPending(reqScope)]);
      if (!mountedRef.current || scopeRef.current !== reqScope || seq !== readSeq.current) return;
      setMessages(history.messages);
      setPending(drafts.items.filter(p => p.kind === 'v3-record-patch'));
    } catch {
      if (mountedRef.current && scopeRef.current === reqScope && seq === readSeq.current) {
        setFailure('대화를 불러오지 못했어요. 서류는 계속 쓸 수 있어요.');
      }
    }
  }, [scope]);
  useEffect(() => {
    setMessages([]);
    setPending([]);
    exclude([]);
    setSending(false);
    setCancelReady(false);
    setProgress('');
    setPartial('');
    setFailure('');
    id.current = '';
    setInputState(getChatDraft(scope));
    setReview(isReadingDraft(scope));
    setApprovalWaiting(false);
    let active = true;
    void load().finally(() => { if (active) setInitializedScope(scope); });
    const off = onBgRunFinished(r => {
      if (r.scope_key !== scope) return;
      if (sendingLockRef.current || settledRunIdsRef.current.has(r.run_id)) return;
      void load();
    });
    return () => {
      active = false;
      off();
      readSeq.current++;
      streamGenRef.current++;
      lockGenRef.current++;
      sendingLockRef.current = false;
      api.detachStream(scope, id.current);
    };
  }, [load, scope]);
  useEffect(() => {
    if (!sending) {
      setCancelReady(false);
      return;
    }
    startedAtRef.current = Date.now();
    setCancelReady(false);
    const timer = window.setTimeout(() => setCancelReady(true), CANCEL_READY_DELAY_MS);
    return () => window.clearTimeout(timer);
  }, [sending]);
  useEffect(() => {
    if (prompt?.text) {
      setInput(prev => prev ? prev + '\n' + prompt.text : prompt.text);
      area.current?.focus();
    }
  }, [prompt, setInput]);
  useEffect(() => {
    if (chat.current) chat.current.scrollTop = chat.current.scrollHeight;
  }, [messages, partial]);
  useEffect(() => registerSaveGuard('question:' + scope, {
    keptOnMove: true,
    place: title + ' 대화 입력칸',
    isDirty: () => !!inputRef.current.trim() && !sendingLockRef.current,
    isStreaming: () => sendingLockRef.current,
  }), [scope, title]);
  const reviewPrompt = '첫인상 확인\n소개와 첫 항목에서 제가 한 일과 그 결과가 어떻게 읽히는지 한 문장으로 짚어 주세요. 역할이나 판단이 흐릿하다면 한 곳만 알려 주세요. 글은 고치지 마세요.';
  const payload: StreamPayload = {
    scope_key: scope, mode: 'write', target_id: target.id, output_id: output.id, agent: agentId,
    message: input.trim(), exclude_items: excluded,
    target_version: target.updated_at, output_version: draft.version() || output.updated_at,
    ...(review ? { reader_review:true } : {}),
  };
  const linked = draft.value.entries.filter(e => target.linked_source_ids.includes(e.source_id) && !excluded.includes('source:' + e.source_id));
  const send = async (overrideMsg?: string, overrideExcluded?: string[], reading = review) => {
    const sentMsg = (overrideMsg !== undefined ? overrideMsg : inputRef.current).trim();
    const effectiveExcluded = overrideExcluded ?? excluded;
    const effectiveLinked = draft.value.entries.filter(
      e => target.linked_source_ids.includes(e.source_id) && !effectiveExcluded.includes('source:' + e.source_id)
    );
    if (initializing || cancelLock.current || sendingLockRef.current || runningRef.current || decidingRef.current || decidingLockRef.current || !sentMsg || (!reading && !effectiveLinked.length)) return;
    overflow.settle(null);
    sendingLockRef.current = true;
    streamStarted.current = false;
    const myLock = ++lockGenRef.current;
    const reqScope = scope;
    const reqGen = ++streamGenRef.current;
    readSeq.current++;
    const isStale = () => !mountedRef.current || scopeRef.current !== reqScope || streamGenRef.current !== reqGen;
    const releaseLock = () => {
      if (lockGenRef.current === myLock) sendingLockRef.current = false;
    };
    if (overrideExcluded !== undefined) exclude(overrideExcluded);
    const reqPayload: StreamPayload = { ...payload, scope_key: reqScope, message: sentMsg, exclude_items: effectiveExcluded, reader_review: reading };
    const tempUserMsgId = `u-${Date.now()}-${Math.random().toString(36).slice(2, 6)}`;
    let accPartial = '';
    let addedOptimistic = false;
    setSending(true); setFailure(''); setPartial(''); setProgress('보낼 글을 확인하고 있어요.');
    try {
      const flushed = await draft.flush();
      if (isStale()) return;
      if (!flushed) {
        setFailure('저장하지 못한 서류 내용이 있어 보내지 않았어요. 위 저장 안내를 먼저 확인해 주세요.');
        return;
      }
      reqPayload.output_version = draft.version() || output.updated_at;
      addedOptimistic = true;
      setMessages(prev => [...prev, { id: tempUserMsgId, role: 'user', text: sentMsg }]);
      streamStarted.current = true;
      await streamAI(reqPayload, {
        onMeta: m => { if (!isStale()) { id.current = m.run_id; setProgress(reading ? '소개와 첫 항목을 읽고 있어요.' : '선택한 경험을 읽고 있어요.'); } },
        onApprovalWait: waiting => { if (!isStale()) setApprovalWaiting(waiting); },
        onStatus: msg => { if (!isStale()) setProgress(msg); },
        onDelta: s => {
          if (isStale()) return;
          accPartial += s;
          setPartial(p => p + s);
        },
        onReset: () => { if (!isStale()) { accPartial = ''; setPartial(''); } },
        onDone: res => {
          if (res.run_id) markRunSettled(res.run_id);
          if (isStale()) return;
          readSeq.current++;
          setMessages(res.chat.messages);
          const issue = extractAiReplyIssue(res.patches);
          if (!issue && !res.incomplete) {
            if (inputRef.current.trim() === sentMsg) setInput('');
            exclude([]);
          }
          void load();
        },
        onError: e => {
          if (e.run_id) markRunSettled(e.run_id);
          if (isStale()) return;
          if (isOverflow(e.code)) {
            // 보내기 전에 멈췄다. 대화는 그대로 두고, 덜어 내면 같은 부탁을 다시 보낸다.
            setMessages(prev => prev.filter(m => m.id !== tempUserMsgId));
            void overflow.confirm(reqPayload).then(ids => { if (ids) void sendRef.current(sentMsg, ids, reading); });
            return;
          }
          if (e.approvalDeclined || e.cancelled || notSent(e.code)) {
            setMessages(prev => prev.filter(m => m.id !== tempUserMsgId));
            if (notSent(e.code)) setFailure(e.message);
            return;
          }
          if (e.chat?.messages) {
            readSeq.current++;
            setMessages(e.chat.messages);
          } else {
            const retryOpts = reading || effectiveExcluded.length ? { ...(reading ? {reader_review:true} : {}), exclude_items: effectiveExcluded } : undefined;
            setMessages(prev => [...prev, makeLocalIncompleteMessage(sentMsg, accPartial, e.message, retryOpts)]);
          }
          if (e.chat?.messages && !extractAiReplyIssue(e.chat.messages[e.chat.messages.length - 1]?.patches)) setFailure(e.message);
        },
      });
    } catch (e) {
      if (!isStale()) {
        if (addedOptimistic) setMessages(prev => prev.filter(m => m.id !== tempUserMsgId));
        setFailure(e instanceof Error ? e.message : '답변을 받지 못했어요.');
      }
    } finally {
      releaseLock();
      if (!isStale()) { id.current = ''; setPartial(''); setSending(false); setProgress(''); setApprovalWaiting(false); }
    }
  };
  const cancel = async () => {
    if (cancelLock.current || (sending && !running && (!cancelReady || !isCancelGuardElapsed(startedAtRef.current)))) return;
    const runId = id.current || getActiveRunForScope(scope)?.run_id;
    if (!runId && sending && !streamStarted.current) {
      // 문서 저장을 기다리는 동안 중지하면 저장 뒤에 AI 요청이 시작되지 않아야 한다.
      streamGenRef.current++;
      sendingLockRef.current = false;
      setSending(false);
      setProgress('');
      return;
    }
    cancelLock.current = true;
    setCancelling(true);
    try {
      const result = await api.cancelStream(scope, runId);
      if (result.cancelled) markRunSettled(runId);
      else if (runningRef.current) setFailure('답변을 중지하지 못했어요. 다시 시도해 주세요.');
    } catch (e) {
      setFailure(e instanceof Error ? e.message : '답변을 중지하지 못했어요.');
    } finally {
      cancelLock.current = false;
      setCancelling(false);
    }
  };
  const sendRef = useRef(send);
  sendRef.current = send;
  const decide = async (item: PendingProposalItem, action: ProposalAction, data?: RecordContent) => {
    if (decidingLockRef.current || decidingRef.current) return;
    decidingLockRef.current = true;
    const reqScope = scope;
    const alive = () => mountedRef.current && scopeRef.current === reqScope;
    setDeciding(true); setFailure('');
    try {
      if (action !== 'discard' && !await draft.flush()) {
        if (alive()) setFailure('저장하지 못한 서류 내용이 있어 초안을 반영하지 않았어요. 위 저장 안내를 먼저 확인해 주세요.');
        return;
      }
      if (!alive()) return;
      const res = await proposalsApi.decide({ action, scope_key: reqScope, proposal_id: item.proposal_id,
        message_id: item.message_id, edited_data: data, expected_updated_at: draft.version() });
      if (!alive()) return;
      setPending(ps => ps.filter(p => p.proposal_id !== item.proposal_id));
      if (res.result?.updated_at) {
        draft.apply(res.result);
        if (action !== 'discard' && res.result.content) onDraftApplied?.(res.result.content);
      }
      onNotify(action === 'discard' ? '초안을 버렸어요.' : '선택한 초안을 서류에 담았어요.');
      await Promise.all([load(), onReload()]);
    } catch (e) {
      if (alive()) setFailure(e instanceof Error ? e.message : '초안을 처리하지 못했어요.');
    } finally {
      decidingLockRef.current = false;
      if (mountedRef.current) setDeciding(false);
    }
  };
  const resumed = useResumedText(!sending && running ? scope : '', activeBgRun?.run_id || '');
  const visible = splitStreamingDraft(sending ? partial : resumed);
  const suggest = kind === 'career'
    ? '제가 맡은 일과 팀의 성과를 나눠 경력기술서를 다듬어 주세요. 근거가 없으면 먼저 질문해 주세요.'
    : '이 프로젝트에서 제가 어떤 문제를 왜 그렇게 풀었는지 드러나게 다듬어 주세요. 선택의 이유가 없으면 먼저 물어봐 주세요.';
  return <aside className="desk-conversation" aria-label={title + ' 대화'}>
    <header><MessageSquareText size={18}/><strong>AI와 다듬기</strong>
      {viewing && <div className="record-model"><ScopedAiPicker scopeKey={aiScope} disabled={initializing || busy || approvalWaiting} /></div>}
    </header>
    <div ref={chat} className="desk-dialogue" aria-label="대화 기록">
      {initializing && <Activity label="대화와 초안 불러오는 중"/>}
      {!initializing && !messages.length && !pending.length && <div className="conversation-start">
        <h3>{kind === 'career' ? '어디까지 직접 맡았나요?' : '다른 방법도 검토했나요?'}</h3>
        <p>선택한 경험을 바탕으로 {title}에 쓸 문장을 제안해요. 받기 전에는 내 글이 바뀌지 않아요.</p>
      </div>}
      {messages.map((m, mi) => {
        const replyIssue = m.role === 'assistant' ? extractAiReplyIssue(m.patches) : null;
        const prevUser = mi > 0 && messages[mi - 1]?.role === 'user' ? messages[mi - 1].text : '';
        return <div key={m.id} className={'dialogue-message ' + m.role}>
          <ReplyModel message={m} />
          {m.text && <p>{m.text}</p>}
          {replyIssue && (
            <BrokenAiReply
              issue={replyIssue}
              fallbackRetryMessage={prevUser}
              disabled={busy || !linked.length}
              onRetry={(retryTxt, asked) => {
                if (retryTxt) void send(retryTxt, Array.isArray(asked?.exclude_items) ? asked.exclude_items : undefined, asked?.reader_review === true);
              }}
              onRestoreToInput={(retryTxt, asked) => {
                setInput(retryTxt);
                if (Array.isArray(asked?.exclude_items)) exclude(asked.exclude_items);
                area.current?.focus();
              }}
            />
          )}
          {m.patches?.filter(p => p.kind === 'v3-record-patch' && p.proposal_status !== 'pending').map(p =>
            <small key={p.proposal_id}>{p.proposal_status === 'discarded' ? '버린 초안' : p.proposal_status === 'edited' ? '고쳐서 받은 초안' : '받은 초안'}</small>)}
        </div>;
      })}
      {(sending || running) && <div role="status" className="dialogue-message assistant">
        {visible.visible && <p>{visible.visible}</p>}
        <small>{approvalWaiting && !cancelling ? '승인을 기다리고 있어요.' : <Activity live={false}
          label={cancelling ? '답변 중지 요청 중' : visible.buildingPatch ? '초안의 근거를 정리하고 있어요.' : progress || activeBgRun?.stage || '답변을 기다리고 있어요.'}/>}</small>
      </div>}
      {pending.map(p => <RecordDraftCard key={p.proposal_id} item={p} kind={kind} current={draft.value} busy={busy}
        decide={(action, data) => decide(p, action, data)} />)}
    </div>
    {failure && <div role="alert" className="desk-trouble">{failure}</div>}
    <div className="desk-compose">
      {!linked.length && !review && (() => {
        const hasLinkedTargetSources = sources.some(s => s.kind !== 'credential' && target.linked_source_ids.includes(s.id));
        const hasLinkedEntries = draft.value.entries.some(e => target.linked_source_ids.includes(e.source_id));
        const allExcludedByUser = hasLinkedEntries;
        return <div className="record-chat-link-help" role="status">
          <p>{allExcludedByUser
            ? '함께 볼 경험을 하나 이상 포함해 주세요.'
            : draft.value.entries.length
              ? '이 서류에 담긴 경험 중 현재 지원서에 연결된 경험이 있어야 AI와 다듬을 수 있어요. 문서 편집은 지금도 계속할 수 있어요.'
              : hasLinkedTargetSources
                ? '먼저 서류에 경험을 추가해 주세요.'
                : '이 지원서에 연결된 경험이 아직 없어요. 경험을 연결한 뒤 서류에 추가하면 AI와 함께 다듬을 수 있어요.'}</p>
          {!allExcludedByUser && !hasLinkedEntries && (
            <button type="button" className="btn sm" disabled={busy} onClick={async () => {
              if (await confirmAndFlushBeforeLeave()) onLinkSources();
            }}>지원서에 경험 연결하기</button>
          )}
        </div>;
      })()}
      {!input && !busy && (linked.length > 0 || draft.value.entries.length > 0 || draft.value.summary.trim() || draft.value.headline.trim()) && <div className="desk-asks">
        {linked.length > 0 && <><button type="button" onClick={() => { setInput(suggest); area.current?.focus(); }}>직무에 맞게 다듬기</button>
        <button type="button" onClick={() => { setInput('제 경험에서 근거가 가장 부족한 부분을 한 가지만 물어봐 주세요.'); area.current?.focus(); }}>빠진 근거 묻기</button></>}
        <button type="button" onClick={() => { setInput(reviewPrompt, true); area.current?.focus(); }}>첫인상 확인하기</button>
      </div>}
      {review && <div className="fc-read-again"><small>소개와 첫 항목만 읽어요. 이전 대화와 경험 원문은 보내지 않아요.</small> <button type="button" className="fc-link" disabled={busy} onClick={() => setInput('')}>첫인상 확인 취소</button></div>}
      {!busy && <RequestOverflow message={input} review={overflow} />}
      <div className="desk-entry">
        <textarea key={scope} aria-label={title + '에 관해 AI에게 할 말'} rows={3} placeholder="수정하고 싶은 부분을 알려 주세요 (Enter 전송 · Shift+Enter 줄바꿈)" ref={area}
          value={input} disabled={busy} onChange={e => setInput(e.target.value)}
          onCompositionEnd={() => { lastCompEndRef.current = Date.now(); }}
          onKeyDown={e => { if (shouldSubmitChatKey(e, 'enter', lastCompEndRef.current)) { e.preventDefault(); if (!overLimit) void send(); } }}/>
        {sending || running || cancelling ? <button aria-label="답변 중지" className="btn" aria-busy={cancelling}
            disabled={cancelling || (sending && !running && !cancelReady)}
            title={!sending || running || cancelReady ? '답변을 중지해요' : '방금 보냈어요. 잠시 뒤 중지할 수 있어요'}
            onClick={() => void cancel()}>
            {cancelling ? <Activity variant="icon" label=""/> : <Square size={14} aria-hidden="true"/>}</button>
          : <button className="btn accent" aria-label="AI에게 보내기" aria-busy={initializing} disabled={initializing || overLimit || busy || !input.trim() || (!review && !linked.length)} onClick={() => void send()}><ArrowUp size={17}/></button>}
      </div>
    </div>
  </aside>;
}
