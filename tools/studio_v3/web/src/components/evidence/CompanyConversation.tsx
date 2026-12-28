import { notSent } from '../../utils/materialPrivacy';
import { useCallback, useEffect, useRef, useState } from 'react';
import { ArrowUp, BookOpenText, ExternalLink, MessagesSquare, Square } from 'lucide-react';
import { api, streamAI, type StreamPayload } from '../../api';
import type { ChatMessage, TargetItem } from '../../types';
import { getActiveRunForScope, onBgRunFinished, useScopeRunning, useViewingScope } from '../../utils/bgRunsStore';
import { getChatDraft, saveChatDraft } from '../../utils/chatDraftStore';
import { CANCEL_READY_DELAY_MS, isCancelGuardElapsed, shouldSubmitChatKey } from '../../utils/chatInputGuard';
import { registerSaveGuard } from '../../utils/saveGuard';
import { BrokenAiReply, extractAiReplyIssue, makeLocalIncompleteMessage } from '../BrokenAiReply';
import { RequestMaterialsPreview } from '../RequestMaterialsPreview';
import { ReplyModel, ScopedAiPicker } from '../ScopedAiPicker';
import { Activity } from '../motion/Activity';
import './company.css';

type Props = {
  target: TargetItem; agentId: string; disabled: boolean; sources: number;
  add: () => void; openPosting: () => void;
};
const ideas = [
  ['실제로 하는 일', '공고를 읽고 실제로 맡을 일을 설명해 주세요. 명시된 업무와 추측을 구분해 주세요.'],
  ['필수와 우대 조건', '필수 조건과 우대 조건을 원문과 함께 나눠 주세요. 공고에 명시되지 않은 조건은 빼 주세요.'],
  ['더 확인할 점', '이 회사와 직무에 지원하기 전에 더 확인할 것이 있다면 가장 중요한 것부터 알려 주세요.'],
];
export function CompanyConversation({target, agentId, disabled, sources, add, openPosting}: Props) {
  const aiScope = `target:${target.id}`;
  const scope = `${aiScope}:consult`;
  useViewingScope(scope);
  const [messages, setMessages] = useState<ChatMessage[]>([]);
  const [input, setInputState] = useState(() => getChatDraft(scope));
  const [excluded, exclude] = useState<string[]>([]);
  const [overLimit, setOverLimit] = useState(false);
  const [sending, setSending] = useState(false);
  const [cancelReady, setCancelReady] = useState(false);
  const [error, setError] = useState('');
  const [note, setNote] = useState('');
  const [approving, setApproving] = useState(false);
  const id = useRef('');
  const seq = useRef(0);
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
  const settledRunIdsRef = useRef<Set<string>>(new Set());
  const [, setSettledTick] = useState(0);
  const markRunSettled = useCallback((rid?: string | null) => {
    if (!rid) return;
    if (!settledRunIdsRef.current.has(rid)) {
      settledRunIdsRef.current.add(rid);
      setSettledTick((n) => n + 1);
    }
  }, []);
  const dialogue = useRef<HTMLDivElement>(null);
  const textarea = useRef<HTMLTextAreaElement>(null);
  const runningRaw = useScopeRunning(scope);
  const activeBgRun = runningRaw ? getActiveRunForScope(scope) : null;
  const running = Boolean(activeBgRun && !settledRunIdsRef.current.has(activeBgRun.run_id));
  const runningRef = useRef(running);
  runningRef.current = running;
  const busy = sending || running;
  const hasPosting = !!target.posting_text?.trim();
  const hasInput = sources > 0 || hasPosting;
  const setInput = useCallback((next: React.SetStateAction<string>) => {
    setInputState((prev) => {
      const val = typeof next === 'function' ? next(prev) : next;
      saveChatDraft(scopeRef.current, val);
      return val;
    });
  }, []);
  useEffect(() => {
    mountedRef.current = true;
    return () => { mountedRef.current = false; };
  }, []);
  const load = useCallback(async () => {
    const current = ++seq.current;
    const reqScope = scope;
    try {
      const result = await api.getChat(reqScope);
      if (mountedRef.current && scopeRef.current === reqScope && seq.current === current) {
        setMessages(result.messages);
      }
    } catch {
      if (mountedRef.current && scopeRef.current === reqScope && seq.current === current) {
        setError('대화 기록을 불러오지 못했어요. 잠시 뒤 다시 열어 주세요.');
      }
    }
  }, [scope]);
  useEffect(() => {
    setMessages([]);
    setError('');
    exclude([]);
    setSending(false);
    setCancelReady(false);
    setNote('');
    setApproving(false);
    id.current = '';
    setInputState(getChatDraft(scope));
    void load();
    const off = onBgRunFinished(run => {
      if (run.scope_key !== scope) return;
      if (sendingLockRef.current || settledRunIdsRef.current.has(run.run_id)) return;
      void load();
    });
    return () => {
      seq.current++;
      streamGenRef.current++;
      lockGenRef.current++;
      sendingLockRef.current = false;
      off();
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
    if (dialogue.current) dialogue.current.scrollTop = dialogue.current.scrollHeight;
  }, [messages, sending]);
  useEffect(() => registerSaveGuard('question:' + scope, {
    keptOnMove: true,
    place: '기업 대화 입력칸',
    isDirty: () => !!inputRef.current.trim() && !sendingLockRef.current,
    isStreaming: () => sendingLockRef.current,
  }), [scope]);
  const payload: StreamPayload = {
    mode: 'target_intel', consult: true, scope_key: scope, target_id: target.id, agent: agentId,
    message: input.trim(), exclude_items: excluded,
  };
  const send = async (overrideMsg?: string, overrideExcluded?: string[]) => {
    const sentMsg = (overrideMsg !== undefined ? overrideMsg : inputRef.current).trim();
    if (sendingLockRef.current || runningRef.current || disabled || !hasInput || !sentMsg) return;
    sendingLockRef.current = true;
    const myLock = ++lockGenRef.current;
    const reqScope = scope;
    const reqGen = ++streamGenRef.current;
    seq.current++;
    const isStale = () => !mountedRef.current || scopeRef.current !== reqScope || streamGenRef.current !== reqGen;
    const releaseLock = () => {
      if (lockGenRef.current === myLock) sendingLockRef.current = false;
    };
    const effectiveExcluded = overrideExcluded ?? excluded;
    if (overrideExcluded !== undefined) exclude(overrideExcluded);
    const reqPayload: StreamPayload = { ...payload, scope_key: reqScope, message: sentMsg, exclude_items: effectiveExcluded };
    const tempUserMsgId = `u-${Date.now()}-${Math.random().toString(36).slice(2, 6)}`;
    let accDraft = '';
    setSending(true); setError(''); setNote('자료를 확인하고 있어요.');
    setMessages(prev => [...prev, { id: tempUserMsgId, role: 'user', text: sentMsg }]);
    try {
      await streamAI(reqPayload, {
        onApprovalWait: waiting => { if (isStale()) return; setApproving(waiting); setNote(waiting ? '승인 창에서 보낼 내용을 확인해 주세요.' : '자료를 읽고 있어요.'); },
        onMeta: event => {
          if (isStale()) return;
          id.current = event.run_id;
          setNote('공고와 자료를 함께 읽고 있어요.');
        },
        onStatus: msg => { if (!isStale()) setNote(msg); },
        onDelta: chunk => {
          if (isStale()) return;
          accDraft += chunk;
          setNote('답변과 근거를 대조하고 있어요.');
        },
        onReset: () => { if (!isStale()) accDraft = ''; },
        onDone: result => {
          if (result.run_id) markRunSettled(result.run_id);
          if (isStale()) return;
          seq.current++;
          setMessages(result.chat.messages);
          const issue = extractAiReplyIssue(result.patches);
          if (!issue && !result.incomplete) {
            if (inputRef.current.trim() === sentMsg) setInput('');
            exclude([]);
          }
        },
        onError: problem => {
          if (problem.run_id) markRunSettled(problem.run_id);
          if (isStale()) return;
          if (problem.approvalDeclined || problem.cancelled || notSent(problem.code)) {
            setMessages(prev => prev.filter(m => m.id !== tempUserMsgId));
            if (notSent(problem.code)) setError(problem.message);
            return;
          }
          if (problem.chat?.messages) {
            seq.current++;
            setMessages(problem.chat.messages);
          } else {
            const retryOpts = effectiveExcluded.length ? { exclude_items: effectiveExcluded } : undefined;
            setMessages(prev => [...prev, makeLocalIncompleteMessage(sentMsg, accDraft, problem.message, retryOpts)]);
          }
          if (problem.chat?.messages && !extractAiReplyIssue(problem.chat.messages[problem.chat.messages.length - 1]?.patches)) setError(problem.message);
        },
      });
    } catch (e) {
      if (!isStale()) {
        setMessages(prev => prev.filter(m => m.id !== tempUserMsgId));
        setError(e instanceof Error ? e.message : '답변을 받지 못했어요.');
      }
    } finally {
      releaseLock();
      if (!isStale()) { id.current = ''; setSending(false); setApproving(false); setNote(''); }
    }
  };
  return <aside className="company-conversation" aria-label="공고와 기업 자료 대화" id="sec-consult">
    <header><MessagesSquare size={18}/><h2>공고에 대해 물어보기</h2>
      {hasInput && <ScopedAiPicker scopeKey={aiScope} disabled={busy || disabled || approving} />}
    </header>
    <p>이 공고와 모아 둔 자료로 답해요. 내 경험과 서류는 보내지 않아요.</p>
    <div className="consult-library">
      <button type="button" onClick={openPosting}><BookOpenText size={14}/>{hasPosting ? '공고 원문' : '공고 추가'}</button>
      <button type="button" onClick={add}>기업 자료 {sources}건 · 추가</button>
    </div>
    {(messages.length > 0 || busy) && <div className="consult-thread" ref={dialogue} aria-label="기업 대화 기록" tabIndex={0}>
      {messages.map((m, mi) => {
        const replyIssue = m.role === 'assistant' ? extractAiReplyIssue(m.patches) : null;
        const prevUser = mi > 0 && messages[mi - 1]?.role === 'user' ? messages[mi - 1].text : '';
        return <div className={'consult-message ' + m.role} key={m.id}>
          {m.role === 'assistant' && m.agent ? <ReplyModel message={m} /> : <b>{m.role === 'user' ? '나' : 'AI 답변'}</b>}
          {(m.text || !replyIssue) && <p>{m.text || '답변을 마치지 못했어요. 다시 질문해 주세요.'}</p>}
          {replyIssue && (
            <BrokenAiReply
              issue={replyIssue}
              fallbackRetryMessage={prevUser}
              disabled={busy || disabled}
              onRetry={(retryTxt, asked) => {
                if (retryTxt) void send(retryTxt, Array.isArray(asked?.exclude_items) ? asked.exclude_items : undefined);
              }}
              onRestoreToInput={(retryTxt, asked) => {
                setInput(retryTxt);
                if (Array.isArray(asked?.exclude_items)) exclude(asked.exclude_items);
                textarea.current?.focus();
              }}
            />
          )}
          {m.role === 'assistant' && !replyIssue && (m.citations?.length ? <details className="consult-citations">
            <summary>원문에서 확인한 구절 {m.citations.length}개</summary>
            {m.citations.map((ref, index) => <div key={index}>
              <blockquote>{ref.quote}</blockquote>
              {/^https?:\/\//i.test(ref.url) ? <a href={ref.url} target="_blank" rel="noreferrer">{ref.title} <ExternalLink size={11}/></a> : <span>{ref.title}</span>}
            </div>)}
          </details> : <small>출처와 대조할 수 있는 인용이 없어요. 원문을 확인해 주세요.</small>)}
        </div>;
      })}
      {busy && <p role="status" className="consult-progress">{!approving && <Activity variant="icon" label="" />} {note || '답변을 기다리고 있어요.'}</p>}
    </div>}
    {!hasInput ? <p>공고 내용이나 회사 소개 자료를 먼저 넣어 주세요.</p> : <>
      {!busy && !input && <div className="consult-ideas">{ideas.map(([label, message]) => <button type="button" key={label}
        onClick={() => {setInput(message); textarea.current?.focus();}}>{label}</button>)}</div>}
      {error && <div role="alert" className="desk-trouble">{error}</div>}
      {disabled && <p>자료를 저장하거나 분석을 마친 뒤 질문할 수 있어요.</p>}
      {input && <RequestMaterialsPreview onLimitChange={setOverLimit} payload={payload} disabled={busy || disabled} onExclude={exclude}
        revision={target.updated_at + ':' + (messages[messages.length - 1]?.id || '')}/>}
      <div className="desk-entry">
        <textarea key={scope} ref={textarea} rows={2} aria-label="기업이나 직무에 관해 궁금한 점" value={input} disabled={busy}
          onChange={e => setInput(e.target.value)}
          onCompositionEnd={() => { lastCompEndRef.current = Date.now(); }}
          placeholder="어떤 점이 궁금하세요?"
          onKeyDown={e => { if (shouldSubmitChatKey(e, 'enter', lastCompEndRef.current)) { e.preventDefault(); if (!overLimit) void send(); } }}/>
        {busy ? <button className="btn" aria-label="기업 답변 중지" disabled={sending && !running && !cancelReady}
            title={!sending || running || cancelReady ? '기업 답변을 중지해요' : '방금 보냈어요. 잠시 뒤 중지할 수 있어요'}
            onClick={() => {
              if (sending && !running && (!cancelReady || !isCancelGuardElapsed(startedAtRef.current))) return;
              const targetRunId = id.current || getActiveRunForScope(scope)?.run_id;
              void api.cancelStream(scope, targetRunId).finally(() => markRunSettled(targetRunId));
            }}><Square size={14}/></button>
          : <button className="btn accent" aria-label="기업 질문 보내기" onClick={() => void send()} disabled={overLimit || !input.trim() || disabled}><ArrowUp size={17}/></button>}
      </div>
    </>}
  </aside>;
}
