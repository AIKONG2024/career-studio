// 서류 쓰는 방의 화면 조각(ChatPane). 상태와 처리 함수는 TargetWriteView 가 갖고 있어요
import { readerAsk, draftAsk } from '../../focus/readerAsk';
import React, { useEffect, useRef, useState } from 'react';
import { BrokenAiReply, extractAiReplyIssue } from '../../BrokenAiReply';
import { formatChatTime } from '../../../utils/coverChatMeta';
import { RichChatText } from '../../../utils/text';
import { Check, Send, Sparkles, Square } from 'lucide-react';
import { scrollContainerToProposalAnchor } from '../../ProposalArrivalDock';
import { WaitNotice } from '../../WaitNotice';
import { ReplyModel, ScopedAiPicker, useScopedAgent } from '../../ScopedAiPicker';
import { StreamInterruptedBanner } from '../../StreamInterruptedBanner';
import { clearAbortedStream, type AbortedStreamRecord } from '../../../utils/streamAbortStore';
import { shouldSubmitChatKey } from '../../../utils/chatInputGuard';
import { NewCardJumpButton } from '../../NewCardJumpButton';
import { RequestOverflow, type ShortcutReview } from '../../RequestMaterialsPreview';
import { messageProblem } from '../../../utils/requestReview';
import { Activity } from '../../motion/Activity';
import type { ChatMessage, OutputItem, SourceItem, TargetItem } from '../../../types';
import type { PendingProposalItem } from '../../../types_proposals';
import type { PlanFromChat } from '../cover/CoverInspector';
import type { CoverPlanData } from '../../../types_decisions';
import { type DocTab } from '../../write/constants';
import type { CompanyPoint } from '../../../utils/companyPoints';
import { asksForExperienceAdvice, optsFromAsk, type SendAI } from '../sendOpts';

/** 이전 구성을 썼던 제안은 받기 동작 없이 그 자리에서 읽을 수 있다. */
export function PreviousProposal({ item, disabled, discard }: {
  item: PendingProposalItem; disabled: boolean; discard?: (item: PendingProposalItem) => void;
}) {
  const data = item.data || {};
  const plan = item.kind === 'v3-cover-plan';
  const lines = plan ? [data.claim, data.scene, data.link, data.leave_out, data.ask_me]
    : [data.text, data.variant_a?.text, data.variant_b?.text, data.slots?.a?.text, data.slots?.b?.text];
  return <details className="ci-previous-proposal">
    <summary>이전 {plan ? '구성' : '초안'} 보기</summary>
    <small>{item.stale_reason}</small>
    {lines.filter(line => typeof line === 'string' && line.trim()).map((line, index) =>
      <p key={index}>{line}</p>)}
    {discard && <button type="button" className="btn sm" disabled={disabled}
      onClick={() => discard(item)}>이전 제안 버리기</button>}
  </details>;
}

interface Props {
  previousProposals?: PendingProposalItem[];
  onDiscardPrevious?: (item: PendingProposalItem) => void;
  onUseInPlan?: PlanFromChat['use'];
  planEdited?: boolean;
  hasText: boolean;
  hasMaterial: boolean;
  question?: string;
  chatScrollRef: React.RefObject<HTMLDivElement>;
  chatNearBottomRef: React.MutableRefObject<boolean>;
  setChatJumpLabel: React.Dispatch<React.SetStateAction<string | null>>;
  messages: ChatMessage[];
  streaming: boolean;
  bgRunning: boolean;
  opening: boolean;
  pendingActivity: string;
  requestBusy: boolean;
  showLiveActivity: boolean;
  stopRequest: () => Promise<void>;
  canceling: boolean;
  docTab: DocTab;
  sendAI: SendAI;
  proposalRoundByMsg: Record<string, string>;
  activeDraftId?: string;
  showCoverDraft: (proposalId: string) => void;
  scopeKey: string;
  setMobilePane: React.Dispatch<React.SetStateAction<"chat" | "card">>;
  scrollTargetCardIntoView: (kind: "plan" | "draft" | "compare") => void;
  resumeProposalAnchorRef: React.RefObject<HTMLDivElement>;
  portfolioProposalAnchorRef: React.RefObject<HTMLDivElement>;
  splitRightRef: React.RefObject<HTMLElement>;
  streamView: { visible: string; buildingPatch: boolean; };
  statusNote: string;
  approvalWaiting: boolean;
  elapsedSec: number;
  lastRunSec: number | null;
  agentId: string;
  abortedStream: AbortedStreamRecord | null;
  setChatInput: React.Dispatch<React.SetStateAction<string>>;
  chatInputRef: React.RefObject<HTMLTextAreaElement>;
  setAbortedStream: React.Dispatch<React.SetStateAction<AbortedStreamRecord | null>>;
  chatJumpLabel: string | null;
  chatEndRef: React.RefObject<HTMLDivElement>;
  selectedCitedSources: SourceItem[];
  selectedCompanyPoints: CompanyPoint[];
  includeCreds: boolean;
  activeOutput: OutputItem | null;
  readingHint?: string;
  /** 분량이 넘쳐 멈춘 요청. 넘치지 않으면 비어 있다 */
  shortcutReview: ShortcutReview;
  /** 1단계 기업조사를 마치기 전. 글쓰기와 첫인상 확인은 되고, 초안 부탁만 잠근다 */
  researchLocked: boolean;
  target: TargetItem;
  chatInput: string;
  coverPlan: CoverPlanData | null;
  setRequestExclusions: React.Dispatch<React.SetStateAction<string[]>>;
  cancelReady: boolean;
}

export const ChatPane: React.FC<Props> = ({
  hasText, hasMaterial, question, onUseInPlan, planEdited, previousProposals = [], onDiscardPrevious,
  chatScrollRef,
  chatNearBottomRef,
  setChatJumpLabel,
  messages,
  streaming,
  bgRunning,
  opening, pendingActivity, requestBusy, showLiveActivity, stopRequest, canceling,
  docTab,
  sendAI,
  proposalRoundByMsg,
  activeDraftId,
  showCoverDraft,
  scopeKey,
  setMobilePane,
  scrollTargetCardIntoView,
  resumeProposalAnchorRef,
  portfolioProposalAnchorRef,
  splitRightRef,
  streamView,
  statusNote,
  approvalWaiting,
  elapsedSec,
  lastRunSec,
  agentId,
  abortedStream,
  setChatInput,
  chatInputRef,
  setAbortedStream,
  chatJumpLabel,
  chatEndRef,
  selectedCitedSources,
  selectedCompanyPoints,
  includeCreds,
  activeOutput,
  readingHint,
  shortcutReview,
  researchLocked,
  target,
  chatInput,
  coverPlan,
  setRequestExclusions,
  cancelReady,
}) => {
  const busy = requestBusy;
  const previous = new Map(previousProposals.map(p => [p.proposal_id, p]));
  const aiScope = `target:${target.id}`;
  const effectiveAgent = useScopedAgent(aiScope, agentId);
  const tip = readerAsk({ doc: docTab, level: target.application_level, hasMaterial, hasText, question });
  const usingReference = docTab === 'cover' && !!activeOutput?.content.reference_pick;
  const usingExample = docTab !== 'cover' && !!activeOutput?.content.document_format;
  const canAsk = usingReference && !!chatInput.trim();
  const [replyChoice, setReplyChoice] = useState<boolean | null>(null);
  useEffect(() => { setReplyChoice(null); }, [canAsk, scopeKey, activeOutput?.content.reference_pick]);
  const replyOnly = canAsk && (replyChoice ?? asksForExperienceAdvice(chatInput));
  const sendTyped = () => replyOnly ? sendAI(undefined, { replyOnly: true }) : sendAI();
  const lastCompEndRef = useRef(0);
  const overLimit = Boolean(messageProblem(chatInput));
  return (
  <>
        {/* AI 대화 영역 */}
        <div
          ref={chatScrollRef}
          className="chat-scroll"
          onScroll={(e) => {
            const el = e.currentTarget;
            const nearBottom = el.scrollHeight - el.scrollTop - el.clientHeight <= 72;
            chatNearBottomRef.current = nearBottom;
            if (nearBottom) {
              setChatJumpLabel(null);
            }
          }}
        >
          {messages.length === 0 && !busy && !opening && activeOutput && (
            <div className="fc-chat-start">
              <span className="fc-chat-label"><Sparkles size={15} aria-hidden /> AI와 대화</span>
              <h3>{usingReference && !hasText ? hasMaterial ? '어떤 장면을 살릴까요?' : '어떤 경험을 담을까요?' : tip.title}</h3>
              <p>{usingReference && !hasText
                ? !hasMaterial ? '문항에서 경험을 하나 고르면, 참고 글의 흐름에 맞춰 내 이야기를 준비할 수 있어요.'
                  : coverPlan ? '문항에서 고른 흐름으로 초안을 부탁하거나 여기서 궁금한 점을 물어보세요.'
                    : '어떤 경험을 쓸지 먼저 물어보세요. 초안을 쓰려면 문단별 근거와 구성을 확인해 주세요.'
                : readingHint || tip.lead}</p>
              <div className="fc-chat-choices">
                <button
                  type="button"
                  className="btn sm"
                  disabled={researchLocked && !hasText}
                  onClick={() => void sendAI(
                    tip.message,
                    hasText ? { readerReview: true } : undefined,
                  )}
                >
                  {tip.primary}
                </button>
                {docTab === 'resume' && hasMaterial && (
                  <button type="button" className="btn sm" disabled={researchLocked} onClick={() => void sendAI('이력서 요약만 다듬어 주세요. 대표 경험에서 제가 직접 한 일을 짧게 보여 주세요. 판단 이유나 결과는 기록에 있을 때만 써 주세요.')}>
                    요약만 다듬기
                  </button>
                )}
                {docTab !== 'cover' && hasMaterial && !usingExample && (
                  <button type="button" className="btn sm" disabled={researchLocked} onClick={() => void sendAI(draftAsk(docTab))}>
                    {docTab === 'resume' ? '이력서 초안 받기' : '슬라이드 초안 받기'}
                  </button>
                )}
              </div>
              <small>{hasText ? '첫인상 확인에는 작성 계획과 이전 대화를 보내지 않아요.' : 'AI 초안은 직접 받아야 내 글에 들어가요.'}</small>
            </div>
          )}

          {messages.map((m, mi) => {
            const patches = (m.patches || []).filter(p => p.proposal_status);
            const propPatches = patches.filter(p => !previous.has(p.proposal_id || ''));
            const replyIssue = m.role === 'assistant' ? extractAiReplyIssue(m.patches) : null;
            const prevUser = mi > 0 && messages[mi - 1]?.role === 'user' ? messages[mi - 1].text : '';
            const pendingCoverPatch = docTab === 'cover'
              ? [...propPatches].reverse().find((p) => p.proposal_status === 'pending' && p.proposal_id && (
                (p.kind === 'v3-cover-draft' && p.data?.text) ||
                (p.kind === 'v3-cover-ab' && p.data?.variant_a?.text && p.data?.variant_b?.text)))
              : null;
            const pendingDocPatch = docTab === 'resume'
              ? propPatches.find((p) => p.kind === 'v3-resume-patch' && p.proposal_status === 'pending')
              : docTab === 'portfolio'
              ? propPatches.find((p) => p.kind === 'v3-portfolio-patch' && p.proposal_status === 'pending')
              : null;
            const statusLabels: Record<string, string> = {
              pending: '결정 대기 중',
              accepted: '초안 받음',
              edited: '고쳐서 받음',
              discarded: '초안 버림',
            };
            const timeLabel = formatChatTime(m.at);
            const roundLabel = proposalRoundByMsg[m.id] || '';
            const isViewingThisCoverDraft = Boolean(
              pendingCoverPatch &&
                activeDraftId && activeDraftId === pendingCoverPatch.proposal_id
            );
            return (
              <div key={m.id} className={`bubble ${m.role === 'user' ? 'user' : 'ai'}`}>
                {docTab !== 'cover' && <ReplyModel message={m} />}
                {docTab === 'cover' && (timeLabel || roundLabel || m.agent) && (
                  <div
                    style={{
                      display: 'flex',
                      justifyContent: 'space-between',
                      alignItems: 'center',
                      gap: 6,
                      marginBottom: 5,
                      fontSize: 'max(12px, 0.8rem)',
                      color: m.role === 'user' ? 'inherit' : 'var(--soft)',
                    }}
                  >
                    <span className="aic-byline">
                      {roundLabel && <span className="pill">{roundLabel}</span>}
                      <ReplyModel message={m} />
                    </span>
                    {timeLabel && <time dateTime={m.at}>{timeLabel}</time>}
                  </div>
                )}
                {m.role === 'assistant' ? (
                  <>
                    {(m.text || '').trim() && <RichChatText text={m.text} hideBrokenFenceFallback={Boolean(replyIssue)} />}
                    {docTab === 'cover' && m.reference_question && mi === messages.length - 1 && !busy && (
                      <p className="muted">아직 새 초안이 나오지 않았어요. 이 질문에 답하면 선택한 구성으로 이어서 쓸 수 있어요.</p>
                    )}
                    {replyIssue && (
                      <BrokenAiReply
                        issue={replyIssue}
                        fallbackRetryMessage={prevUser}
                        disabled={busy}
                        onRetry={(retryTxt, asked) => {
                          if (retryTxt) void sendAI(retryTxt, optsFromAsk(asked), true);
                        }}
                        onRestoreToInput={(retryTxt, asked) => {
                          setChatInput(retryTxt);
                          if (Array.isArray(asked?.exclude_items)) setRequestExclusions(asked.exclude_items);
                          window.setTimeout(() => chatInputRef.current?.focus(), 20);
                        }}
                      />
                    )}
                  </>
                ) : (
                  <>
                    {m.text}
                    {docTab === 'cover' && onUseInPlan && m.role === 'user' && m.text?.trim() &&
                      <div className="ci-chat-to-plan">
                        <select aria-label="내 말을 이번 문항 구성에 담기" value="" disabled={busy}
                          onChange={e => {
                            const field = e.currentTarget.value;
                            if (field === 'correction' || field === 'claim' || field === 'scene' ||
                                field === 'link' || field === 'leave_out') onUseInPlan(m.text, field);
                          }}>
                          <option value="" disabled>구성에 담기</option>
                          <option value="correction">사실 정정</option>
                          <option value="claim">핵심 메시지</option>
                          <option value="scene">강조할 장면</option>
                          <option value="link">직무와 이어지는 점</option>
                          <option value="leave_out">뺄 내용</option>
                        </select>
                      </div>}
                  </>
                )}
                {patches.map(p => {
                  const old = previous.get(p.proposal_id || '');
                  return old && <PreviousProposal key={old.proposal_id} item={old} disabled={busy} discard={onDiscardPrevious} />;
                })}
                {propPatches.length > 0 && (
                  <div style={{ marginTop: 8, paddingTop: 7, borderTop: '1px solid var(--rule)', display: 'flex', gap: 6, flexWrap: 'wrap', alignItems: 'center' }}>
                    {propPatches.map((pp, idx) => (
                      <span
                        key={pp.proposal_id || idx}
                        className={`pill ${pp.proposal_status === 'accepted' || pp.proposal_status === 'edited' ? 'pill-ok' : pp.proposal_status === 'pending' ? 'pill-accent' : ''}`}
                      >
                        {statusLabels[pp.proposal_status || ''] || '처리됨'}
                      </span>
                    ))}
                    {isViewingThisCoverDraft && (
                      <span className="pill pill-ok" aria-current="true">
                        <Check size={11} aria-hidden="true" /> 지금 보는 중
                      </span>
                    )}
                    {pendingCoverPatch && (
                      <button
                        type="button"
                        className={`btn sm ${isViewingThisCoverDraft ? '' : 'accent'}`}
                        onClick={() => showCoverDraft(pendingCoverPatch.proposal_id!)}
                      >
                        <Sparkles size={11} aria-hidden="true" /> {isViewingThisCoverDraft ? '초안 카드로 이동' : '서류에서 초안 보기'}
                      </button>
                    )}
                    {pendingDocPatch && (
                      <button
                        type="button"
                        className="btn sm accent"
                        onClick={() => {
                          setMobilePane('card');
                          const targetAnchor = docTab === 'resume' ? resumeProposalAnchorRef.current : portfolioProposalAnchorRef.current;
                          scrollContainerToProposalAnchor(splitRightRef.current, targetAnchor, true);
                        }}
                      >
                        <Sparkles size={11} aria-hidden="true" /> 서류에서 초안 보기
                      </button>
                    )}
                  </div>
                )}
              </div>
            );
          })}

          {showLiveActivity && opening && !busy && (
            <div className="bubble ai"><Activity label="대화 기록 불러오는 중" /></div>
          )}
          {streaming && !pendingActivity && (
            <div className="bubble ai">
              {streamView.visible ? (
                <>
                  <RichChatText text={streamView.visible} />
                  {streamView.buildingPatch && (
                    <div style={{ marginTop: 8, display: 'inline-flex', alignItems: 'center', gap: 7, fontSize: 'max(12px, 0.8rem)', color: 'var(--accent)', fontWeight: 700 }}>
                      <Activity label="제안 정리 중" />
                    </div>
                  )}
                </>
              ) : (
                <div style={{ display: 'flex', flexDirection: 'column', gap: 4, color: 'var(--mute)' }}>
                  <span style={{ display: 'inline-flex', alignItems: 'center', gap: 8 }}>
                    {approvalWaiting ? <span role="status">보내려면 승인이 필요해요.</span>
                      : <Activity label={statusNote || 'AI 응답 받는 중'} />}
                    {elapsedSec >= 5 && <span style={{ fontSize: 'max(12px, 0.8rem)', color: 'var(--faint)' }}>({elapsedSec}초)</span>}
                  </span>
                  {!approvalWaiting && <WaitNotice elapsedSec={elapsedSec} lastSeconds={lastRunSec} agentId={effectiveAgent} />}
                </div>
              )}
            </div>
          )}
          {!streaming && bgRunning && !pendingActivity && showLiveActivity && (
            <div className="bubble ai">
              {streamView.visible && <RichChatText text={streamView.visible} hideBrokenFenceFallback />}
              <Activity label={streamView.buildingPatch ? '초안을 정리하고 있어요.' : statusNote || 'AI 응답 받는 중'} />
              {elapsedSec >= 5 && <span className="chat-composer-hint"> ({elapsedSec}초)</span>}
            </div>
          )}
          {!busy && abortedStream && (
            <StreamInterruptedBanner
              record={abortedStream}
              disabled={busy}
              onRestoreToInput={(msg) => {
                setChatInput(msg);
                window.setTimeout(() => chatInputRef.current?.focus(), 30);
              }}
              onRetryNow={(msg, opts) => {
                void sendAI(msg, opts, true);
              }}
              onDismiss={() => {
                clearAbortedStream(scopeKey);
                setAbortedStream(null);
              }}
            />
          )}
          {chatJumpLabel && (
            <NewCardJumpButton
              label={chatJumpLabel}
              onClick={() => {
                const reduced =
                  typeof window !== 'undefined' && window.matchMedia?.('(prefers-reduced-motion: reduce)').matches;
                chatNearBottomRef.current = true;
                setChatJumpLabel(null);
                chatEndRef.current?.scrollIntoView({ behavior: reduced ? 'auto' : 'smooth', block: 'end' });
              }}
            />
          )}
          <div ref={chatEndRef} />
        </div>

        {messages.length > 0 && readingHint && !busy && !chatInput && (
          <small className="fc-chat-label">{readingHint}</small>
        )}
        {messages.length > 0 && hasText && !busy && !chatInput && (
          <div className="fc-read-again">
            <button type="button" className="fc-link" onClick={() => void sendAI(tip.message, {readerReview:true})}>첫인상 확인하기</button>
            <small>작성한 글만 읽어요</small>
          </div>
        )}
        {docTab === 'cover' && !shortcutReview.pending && (!usingReference || !!chatInput.trim()) && (
          <div
            style={{
              display: 'flex', alignItems: 'center', gap: 6,
              padding: '5px 14px',
              borderTop: '1px solid var(--rule)',
              background: selectedCitedSources.length > 0 || selectedCompanyPoints.length > 0 ? 'var(--accent-soft)' : 'var(--soft-bg)',
              fontSize: 'max(12px, 0.8rem)',
              color: selectedCitedSources.length > 0 || selectedCompanyPoints.length > 0 ? 'var(--accent)' : 'var(--mute)',
              whiteSpace: 'nowrap',
              overflow: 'hidden',
              textOverflow: 'ellipsis',
              flex: 'none',
            }}
            title={[
              selectedCitedSources.length > 0 ? `내 경험: ${selectedCitedSources.map((s) => s.title).join(', ')}` : '',
              selectedCompanyPoints.length > 0 ? `기업 포인트: ${selectedCompanyPoints.map((p) => p.title).join(', ')}` : '',
            ]
              .filter(Boolean)
              .join(' | ')}
          >
            <span style={{ flex: 1, minWidth: 0, overflow: 'hidden', textOverflow: 'ellipsis' }}>
              {selectedCitedSources.length > 0 || selectedCompanyPoints.length > 0 || includeCreds
                ? [
                    selectedCitedSources.length > 0
                      ? `내 경험 ${selectedCitedSources.length}개 (${selectedCitedSources.map((s) => s.title).join(', ')})`
                      : '',
                    selectedCompanyPoints.length > 0
                      ? `기업 포인트 ${selectedCompanyPoints.length}개 (${selectedCompanyPoints.map((p) => p.title).join(', ')})`
                      : '',
                    includeCreds ? '이력·자격' : '',
                  ]
                    .filter(Boolean)
                    .join(' · ')
                : '경험과 기업 포인트를 고르지 않았어요.'}
            </span>
            {canAsk && <label className="ci-reply-only" title="이번에는 합격 글 원문을 보내지 않고 초안 없이 질문에만 답해요.">
              <input type="checkbox" checked={replyOnly} disabled={busy} onChange={e => setReplyChoice(e.currentTarget.checked)} />
              답변만
            </label>}
          </div>
        )}

        {researchLocked && !busy && <p className="request-material-error request-overflow" role="note">기업조사를 마치면 여기서 부탁할 수 있어요. 할 말은 미리 적어 두어도 돼요.</p>}
        {!busy && <RequestOverflow message={chatInput} review={shortcutReview} />}
        <div className="chat-composer">
          {pendingActivity && <Activity label={pendingActivity} />}
          <textarea
            key={scopeKey}
            ref={chatInputRef}
            className="textarea"
            rows={2}
            placeholder="AI에게 부탁해 보세요"
            aria-label="AI에게 부탁할 내용 입력"
            value={chatInput}
            disabled={busy}
            onChange={(e) => setChatInput(e.target.value)}
            onCompositionEnd={() => {
              lastCompEndRef.current = Date.now();
            }}
            onKeyDown={(e) => {
              if (shouldSubmitChatKey(e, 'enter', lastCompEndRef.current)) {
                e.preventDefault();
                if (!busy && !overLimit && !researchLocked) void sendTyped();
              }
            }}
          />
          <div className="chat-composer-actions">
            {!planEdited && <span className="chat-composer-hint">Enter 전송 · Shift+Enter 줄바꿈</span>}
            <div className="chat-composer-btns">
              <ScopedAiPicker scopeKey={aiScope} disabled={busy || opening || canceling || approvalWaiting} />
              {(streaming || bgRunning) && (
                <button
                  type="button"
                  className="btn"
                  disabled={canceling || (!bgRunning && !cancelReady)} aria-busy={canceling}
                  title={bgRunning || cancelReady ? 'AI 응답을 중단해요' : '방금 보냈어요. 잠시 뒤 중단할 수 있어요'}
                  onClick={() => void stopRequest()}
                >
                  {canceling ? <Activity variant="button" label="중단 중" /> : <><Square size={11} aria-hidden="true" /> 중단</>}
                </button>
              )}
              <button
                type="button"
                className="btn solid"
                disabled={busy || overLimit || researchLocked || !chatInput.trim()}
                aria-busy={busy && !approvalWaiting}
                onClick={() => void sendTyped()}
              >
                <Send size={12} aria-hidden="true" /> {planEdited ? '구성 저장 후 전송' : '전송'}
              </button>
            </div>
          </div>
        </div>
  </>
  );
};
