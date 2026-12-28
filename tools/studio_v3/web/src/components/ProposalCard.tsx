import { Activity } from './motion/Activity';
import { useProposalNumberCheck, type NumberCheckRequest } from './write/state/useNumberCheck';
import { EvidenceReview } from './focus/EvidenceReview';
import { MeaningNotes } from './MeaningNotes';
import React, { useEffect, useMemo, useRef, useState } from 'react';
import { Check, Edit3, Sparkles, X } from 'lucide-react';
import { checkTargetIntel, type IntelEditSection } from '../api_intel_check';
import { ConflictError } from '../api';
import { proposalsApi } from '../api_proposals';
import type { OutputItem, SourceItem, TargetItem } from '../types';
import type { NumberCheckReport, PendingProposalItem } from '../types_proposals';
import { enqueueRecordSave, registerSaveGuard } from '../utils/saveGuard';
import { IntelCheckBadge } from './IntelCheckBadge';
import { NumberCheckBadge } from './NumberCheckBadge';
import { TargetIntelProposalEditor, tidyIntel } from './TargetIntelProposalEditor';
import { PortfolioProposalDiff } from './PortfolioProposalDiff';
import { editPortfolioChange, portfolioProjection } from '../utils/portfolioProjection';
import { getSlideDisplayName } from '../utils/portfolioDiff';
import { captionAfterPick, portfolioImageNames, slideImageChoices } from '../utils/portfolioImageScope';
import { ProposalModelTag } from './ProposalModelTag';
import { CardBoundary } from './CardBoundary';
import './ProposalCard.css';

interface Props {
  proposal: PendingProposalItem;
  currentSource?: SourceItem | null;
  currentTarget?: TargetItem | null;
  currentOutput?: OutputItem | null;
  sources?: SourceItem[];
  blockLabels?: Record<string, string>;
  onDecided: (action: 'accept' | 'edit' | 'discard', res: any) => Promise<void> | void;
  onError: (msg: string) => void;
  guard?: AcceptGuard;
  onEditing?: (editing: boolean) => void;
  /** 받거나 버리는 답을 기다리는 동안 */
  onBusy?: (busy: boolean) => void;
}

/** 초안이 내 글을 바꾸기 전에 지키는 것 */
export interface AcceptGuard {
  prepare?: () => Promise<boolean>; // 방금 친 글부터 저장해요. 못 하면 받지 않아요
  version: () => string | undefined; // 이 창이 보고 있던 글의 판
  onConflict: (e: ConflictError) => void | Promise<void>; // 그사이 다른 창이 바꿨을 때. 카드는 남아 있어요
  queueKey?: string; // 같은 기록의 저장과 차례를 맞춰요. 받는 동안 친 글이 겹친 것으로 보이지 않게
  onSaved?: (record: { id: string; updated_at: string }) => void; // 받아서 바뀐 기록의 새 판. 다음 저장이 나가기 전에 불려요
}

const KIND_TITLES: Record<string, string> = {
  'v3-source-card': '경험 카드 정리 제안',
  'v3-target-intel': '기업 분석 · 전략 제안',
  'v3-resume-patch': '맞춤 이력서 제안',
  'v3-portfolio-patch': '16:9 포트폴리오 제안',
};

function deepClone<T>(obj: T): T {
  return JSON.parse(JSON.stringify(obj ?? {}));
}

function listToLines(arr: any): string {
  return Array.isArray(arr) ? arr.map((x) => String(x ?? '').trim()).filter(Boolean).join('\n') : '';
}

function linesToList(val: string): string[] {
  return val
    .split('\n')
    .map((x) => x.trim())
    .filter(Boolean);
}

/**
 * 쉼표로 나눈 꼬리표를 적는 칸. 적는 글은 이 칸이 갖고 있다: 나눈 값을 도로 이어 보이면 쉼표와 띄어쓰기가 치자마자 사라져
 * 꼬리표를 하나 더 적거나 두 낱말로 적을 수 없다.
 */
const TagsInput: React.FC<{ id: string; tags: string[]; onChange: (tags: string[]) => void }> = ({ id, tags, onChange }) => {
  const [text, setText] = useState(() => tags.join(', '));
  return (
    <input
      id={id}
      className="input"
      value={text}
      onChange={(e) => {
        setText(e.target.value);
        onChange(e.target.value.split(',').map((x) => x.trim()).filter(Boolean));
      }}
    />
  );
};

const ProposalCardBody: React.FC<Props> = ({
  proposal,
  currentSource,
  currentTarget,
  currentOutput,
  sources = [],
  blockLabels = {},
  onDecided,
  onError,
  guard,
  onEditing,
  onBusy,
}) => {
  const [editing, setEditing] = useState(false);
  const [draft, setDraft] = useState<any>(() => deepClone(proposal.data));
  const [activity, setActivity] = useState('');
  const busy = Boolean(activity);
  const busyRef = useRef(false); // 받는 답을 기다리는 중. Esc 가 이것을 본다
  const [intelFocusSection, setIntelFocusSection] = useState<IntelEditSection | null>(null);
  const [intelFocusIndex, setIntelFocusIndex] = useState<number | null>(null);
  const editWrapRef = useRef<HTMLDivElement>(null);
  const editBtnRef = useRef<HTMLButtonElement>(null);
  const cardRef = useRef<HTMLElement>(null);
  const tidied = (data: any) => (proposal.kind === 'v3-target-intel' ? tidyIntel(data) : data);
  const originalJson = useMemo(() => JSON.stringify(tidied(proposal.data ?? {})), [proposal.data]);
  // 나눈 카드: 지금 글과 견줄 것이 없는 새 카드의 초안
  const isNew = proposal.kind === 'v3-new-source';
  const cardTitle = isNew ? String(proposal.data?.title || '').trim() || '이름 없는 카드' : KIND_TITLES[proposal.kind] || 'AI 제안';
  const isModifiedRef = useRef(false);
  isModifiedRef.current = editing && JSON.stringify(tidied(draft ?? {})) !== originalJson;

  const cancelEditing = () => {
    if (busyRef.current) return;
    if (isModifiedRef.current) {
      if (!window.confirm(`${isNew ? `‘${cardTitle}’ 초안을 ` : ''}고쳐서 받기로 수정 중인 내용이 있어요. 고친 내용을 버리고 취소할까요?`)) {
        return;
      }
    }
    setDraft(deepClone(proposal.data));
    setEditing(false);
    window.setTimeout(() => editBtnRef.current?.focus(), 0);
  };

  useEffect(() => {
    return registerSaveGuard(`proposal:${proposal.proposal_id}`, {
      isDirty: () => false,
      hasProposalEdit: () => isModifiedRef.current,
    });
  }, [proposal.proposal_id]);

  useEffect(() => {
    setDraft(deepClone(proposal.data));
    setEditing(false);
  }, [proposal.proposal_id]);

  // 고쳐서 받기를 열 때만 첫 입력 칸에 초점을 둔다. 목록을 다시 읽을 때마다 옮기면 치던 글이 다른 칸으로 간다
  useEffect(() => {
    onEditing?.(editing);
    if (!editing) return;
    window.setTimeout(() => {
      const firstField = editWrapRef.current?.querySelector<HTMLElement>('input, textarea, button');
      firstField?.focus();
    }, 0);
  }, [editing]);

  // Esc로 취소하면 고친 내용이 있을 때만 확인한다. 초안 여럿을 함께 열어 둘 수 있어, 초점이 든 초안만 본다
  useEffect(() => {
    if (!editing) return;
    const onKey = (e: KeyboardEvent) => {
      if (e.key === 'Escape' && !e.isComposing && !e.defaultPrevented && !document.querySelector('dialog[open]') && cardRef.current?.contains(document.activeElement)) {
        e.preventDefault();
        cancelEditing();
      }
    };
    window.addEventListener('keydown', onKey);
    return () => window.removeEventListener('keydown', onKey);
  }, [editing, proposal.data]);

  // 응답과 검사한 입력을 묶는다. 취소하는 순간 원래 카드로 돌아온다.
  const changed = isModifiedRef.current;
  const pendingRequest = useMemo((): NumberCheckRequest | null => {
    if (!changed) return null;
    const byKind: Record<string, 'source_card' | 'new_source' | 'resume' | 'portfolio'> = {
      'v3-source-card': 'source_card', 'v3-new-source': 'new_source',
      'v3-resume-patch': 'resume', 'v3-portfolio-patch': 'portfolio',
    };
    const kind = byKind[proposal.kind];
    if (!kind) return null;
    return {
      kind,
      proposal_id: kind === 'resume' || kind === 'portfolio' ? proposal.proposal_id : undefined,
      source_id: proposal.target_ref?.source_id || currentSource?.id,
      target_id: proposal.target_ref?.target_id || currentTarget?.id,
      output_id: proposal.target_ref?.output_id || currentOutput?.id,
      data: draft,
    };
  }, [changed, draft, proposal.kind, proposal.proposal_id, proposal.target_ref, currentSource?.id, currentTarget?.id, currentOutput?.id]);
  const checks = useProposalNumberCheck(pendingRequest, !!pendingRequest, proposal.number_check);

  const intelTarget = proposal.target_ref?.target_id || currentTarget?.id;
  const intelInput = useMemo(() => changed && proposal.kind === 'v3-target-intel' && intelTarget
    ? { tid: intelTarget, data: tidyIntel(draft) } : null, [changed, proposal.kind, proposal.proposal_id, intelTarget, draft]);
  const [intelResult, setIntelResult] = useState<{ input: typeof intelInput; report: NumberCheckReport | null } | null>(null);
  useEffect(() => {
    if (!intelInput) return;
    let alive = true;
    const timer = window.setTimeout(() => {
      checkTargetIntel(intelInput.tid, intelInput.data)
        .then(report => { if (alive) setIntelResult({ input: intelInput, report }); })
        .catch(() => { if (alive) setIntelResult({ input: intelInput, report: null }); });
    }, 350);
    return () => {
      alive = false;
      window.clearTimeout(timer);
    };
  }, [intelInput]);
  const intelReady = intelInput && intelResult?.input === intelInput;
  const liveNumbers = intelInput ? (intelReady ? intelResult?.report ?? proposal.number_check : null) : checks.report;
  const statusLine = !intelInput ? checks.message : !intelReady
    ? '고친 분석을 자료와 대조하고 있어요.'
    : !intelResult?.report ? '고친 분석을 확인하지 못했어요. 아래 안내는 처음 제안한 분석 기준이에요.' : '';

  const sourceTitleMap = useMemo(() => {
    const m: Record<string, string> = {};
    for (const s of sources) m[s.id] = s.title;
    return m;
  }, [sources]);

  // 포트폴리오 제안의 그림 이름은 이 지원서 포트폴리오 범위(이력서 전용 제외)의 첨부만. 범위 밖은 ‘첨부 그림’으로 보인다.
  const imageScope = useMemo(() => ({...currentTarget, excluded_source_ids: currentOutput?.content?.excluded_source_ids}),
    [currentTarget, currentOutput?.content?.excluded_source_ids]);
  const attachmentNameMap = useMemo(
    () => (proposal.kind === 'v3-portfolio-patch' ? portfolioImageNames(sources, imageScope) : {}),
    [proposal.kind, sources, imageScope]
  );
  const attachmentNames = useMemo(
    () => sources.flatMap((s) => (s.attachments || []).map((a) => a?.name || '')).filter(Boolean),
    [sources]
  );
  // 요청 때 보낸 경험(서버가 받을 때 보는 범위). 없던 옛 제안은 지원서 범위만 본다.
  const basisSourceIds = useMemo(() => {
    const b = proposal.target_ref?.basis?.sources;
    return b && typeof b === 'object' ? Object.keys(b) : null;
  }, [proposal.target_ref]);

  const handleAction = (action: 'accept' | 'edit' | 'discard') => {
    if (busyRef.current) return;
    busyRef.current = true;
    setActivity(action === 'discard' ? '초안 버리는 중' : '초안 저장 중');
    onBusy?.(true);
    // 받는 사이에 떠나면 답이 온 뒤에 옮긴다. 저장되는 글을 버릴지 묻지 않게
    void enqueueRecordSave(`proposal:${proposal.proposal_id}`, () => decide(action));
  };

  const decide = async (action: 'accept' | 'edit' | 'discard') => {
    const taking = action === 'discard' ? undefined : guard;
    try {
      if (taking?.prepare && !(await taking.prepare())) return;
      const send = async () => {
        const r = await proposalsApi.decide({
          scope_key: proposal.scope_key,
          message_id: proposal.message_id,
          proposal_id: proposal.proposal_id,
          action,
          ...(action === 'edit' ? { edited_data: tidied(draft) } : {}),
          ...(taking ? { expected_updated_at: taking.version() } : {}),
        });
        if (r?.result?.updated_at) taking?.onSaved?.(r.result);
        return r;
      };
      const res = await (taking?.queueKey ? enqueueRecordSave(taking.queueKey, send) : send());
      setEditing(false);
      isModifiedRef.current = false;
      await onDecided(action, res);
    } catch (e: any) {
      if (taking && e instanceof ConflictError) await taking.onConflict(e);
      else onError(e?.message || '제안을 처리하지 못했어요.');
    } finally {
      busyRef.current = false;
      setActivity('');
      onBusy?.(false);
    }
  };

  // ==================== 비교 행 계산 ====================
  const diffRows = useMemo(() => {
    const d = proposal.data || {};
    const rows: { key: string; label: string; before: string; after: string }[] = [];

    if (isNew) {
      for (const [k, v] of Object.entries(d.blocks || {})) {
        if (String(v ?? '').trim()) rows.push({ key: k, label: blockLabels[k] || k, before: '', after: String(v).trim() });
      }
      if (d.tags?.length) rows.push({ key: 'tags', label: '태그', before: '', after: d.tags.map((t: string) => `#${t}`).join(' ') });
      return rows;
    }

    if (proposal.kind === 'v3-source-card') {
      const cur = currentSource;
      if (typeof d.title === 'string' && d.title.trim() && d.title.trim() !== (cur?.title || '').trim()) {
        rows.push({ key: 'title', label: '제목', before: cur?.title || '', after: d.title.trim() });
      }
      if (typeof d.org === 'string' && d.org.trim() && d.org.trim() !== (cur?.org || '').trim()) {
        rows.push({ key: 'org', label: '소속', before: cur?.org || '', after: d.org.trim() });
      }
      if (typeof d.period === 'string' && d.period.trim() && d.period.trim() !== (cur?.period || '').trim()) {
        rows.push({ key: 'period', label: '기간', before: cur?.period || '', after: d.period.trim() });
      }
      if (d.blocks && typeof d.blocks === 'object') {
        for (const [k, v] of Object.entries(d.blocks)) {
          const nextStr = String(v ?? '').trim();
          const prevStr = String(cur?.blocks?.[k] ?? '').trim();
          if (nextStr && nextStr !== prevStr) {
            rows.push({
              key: `block:${k}`,
              label: blockLabels[k] || k,
              before: prevStr,
              after: nextStr,
            });
          }
        }
      }
      if (Array.isArray(d.tags) && d.tags.length > 0) {
        const merged = Array.from(new Set([...(cur?.tags || []), ...d.tags.map((x: any) => String(x).trim()).filter(Boolean)]));
        const beforeStr = (cur?.tags || []).map((t) => `#${t}`).join(' ');
        const afterStr = merged.map((t) => `#${t}`).join(' ');
        if (afterStr !== beforeStr) {
          rows.push({ key: 'tags', label: '태그', before: beforeStr, after: afterStr });
        }
      }
      if (rows.length === 0) {
        rows.push({ key: 'none', label: '변경 요약', before: '지금 내용과 같아요', after: '바뀌는 칸이 없어요' });
      }
      return rows;
    }

    if (proposal.kind === 'v3-target-intel') {
      const curT = currentTarget;
      const curI = curT?.intel;
      const coName = d.company_summary?.name || '';
      if (coName && (!curT?.company || ['새 기업', '회사 미정'].includes(curT.company))) {
        rows.push({ key: 'co', label: '회사 이름', before: curT?.company || '', after: coName });
      }
      const dl = d.posting_breakdown?.deadline || '';
      if (dl && !curT?.deadline) {
        rows.push({ key: 'dl', label: '마감일', before: curT?.deadline || '', after: dl });
      }
      if (d.company_summary?.one_liner) {
        rows.push({
          key: 'one_liner',
          label: '기업 한 줄 요약',
          before: curI?.company_summary?.one_liner || '',
          after: d.company_summary.one_liner,
        });
      }
      if (d.strategy?.one_sentence) {
        rows.push({
          key: 'strategy',
          label: '핵심 지원 방향',
          before: curI?.strategy?.one_sentence || '',
          after: d.strategy.one_sentence,
        });
      }
      const recIds: string[] = Array.isArray(d.strategy?.recommended_source_ids) ? d.strategy.recommended_source_ids : [];
      if (recIds.length > 0) {
        const prevNames = (curT?.linked_source_ids || []).map((id) => sourceTitleMap[id]).filter(Boolean);
        const nextNames = recIds.slice(0, 4).map((id) => sourceTitleMap[id]).filter(Boolean);
        rows.push({
          key: 'linked',
          label: '추천 연결 경험',
          before: prevNames.join(', '),
          after: nextNames.join(', '),
        });
      }
      const mustKnows = Array.isArray(d.role_must_knows) ? d.role_must_knows : [];
      if (mustKnows.length > 0) {
        rows.push({
          key: 'must_knows',
          label: `직무 필수 핵심 (${mustKnows.length}건)`,
          before: (curI?.role_must_knows || []).map((x) => `· ${x.title}`).join('\n'),
          after: mustKnows.map((x: any) => `· ${x.title}`).join('\n'),
        });
      }
      const attackPts = Array.isArray(d.strategy?.attack_points) ? d.strategy.attack_points : [];
      if (attackPts.length > 0) {
        rows.push({
          key: 'attack',
          label: `공략 포인트 (${attackPts.length}건)`,
          before: (curI?.strategy?.attack_points || []).map((x) => `· ${x.title}`).join('\n'),
          after: attackPts.map((x: any) => `· ${x.title}`).join('\n'),
        });
      }
      const mustHaves = Array.isArray(d.posting_breakdown?.must_haves) ? d.posting_breakdown.must_haves : [];
      const niceHaves = Array.isArray(d.posting_breakdown?.nice_to_haves) ? d.posting_breakdown.nice_to_haves : [];
      const finCnt = Array.isArray(d.company_summary?.financial_series) ? d.company_summary.financial_series.length : 0;
      const discCnt = Array.isArray(d.company_summary?.recent_disclosures) ? d.company_summary.recent_disclosures.length : 0;
      rows.push({
        key: 'summary_counts',
        label: '함께 채워지는 분석 항목',
        before: curI ? '이전 기업 분석 있음' : '아직 분석 없음',
        after: `필수 요건 ${mustHaves.length}건 · 우대 ${niceHaves.length}건 · 재무 ${finCnt}건 · 공시 ${discCnt}건 (자소서에 쓸 기업 포인트는 문항마다 직접 골라요)`,
      });
      return rows;
    }

    if (proposal.kind === 'v3-resume-patch') {
      const curC = currentOutput?.content || {};
      if (d.headline !== undefined && String(d.headline) !== String(curC.headline || '')) {
        rows.push({ key: 'headline', label: '헤드라인', before: curC.headline || '', after: String(d.headline) });
      }
      if (d.summary !== undefined && String(d.summary) !== String(curC.summary || '')) {
        rows.push({ key: 'summary', label: '핵심 요약', before: curC.summary || '', after: String(d.summary) });
      }
      if (Array.isArray(d.skills)) {
        const beforeSk = Array.isArray(curC.skills) ? curC.skills.join(', ') : '';
        const afterSk = d.skills.join(', ');
        if (beforeSk !== afterSk) {
          rows.push({ key: 'skills', label: '핵심 역량 · 도구', before: beforeSk, after: afterSk });
        }
      }
      if (d.bullets_by_source && typeof d.bullets_by_source === 'object') {
        for (const [sid, lines] of Object.entries(d.bullets_by_source)) {
          const beforeStr = listToLines(curC.bullets_by_source?.[sid]);
          const afterStr = listToLines(lines);
          if (beforeStr !== afterStr) {
            rows.push({
              key: `blt:${sid}`,
              label: `경험 불릿 · ${sourceTitleMap[sid] || '연결된 경험'}`,
              before: beforeStr,
              after: afterStr,
            });
          }
        }
      }
      return rows;
    }

    if (proposal.kind === 'v3-portfolio-patch') {
      // 포트폴리오 비교는 전용 컴포넌트(PortfolioProposalDiff)에서 슬라이드 정체성·그림·설명·꼬리표까지 모두 표시
      return rows;
    }

    return rows;
  }, [proposal, currentSource, currentTarget, currentOutput, blockLabels, sourceTitleMap]);

  // ==================== 고쳐서 받기 편집 폼 ====================
  const renderEditor = () => {
    if (proposal.kind === 'v3-source-card' || isNew) {
      const blocks = draft.blocks && typeof draft.blocks === 'object' ? draft.blocks : {};
      const blockKeys = Object.keys(blocks);
      return (
        <div className="prop-edit-stack" ref={editWrapRef}>
          {draft.title !== undefined && (
            <div className="prop-edit-field">
              <label htmlFor={`prop-title-${proposal.proposal_id}`}>제목</label>
              <input
                id={`prop-title-${proposal.proposal_id}`}
                className="input"
                value={draft.title || ''}
                onChange={(e) => setDraft({ ...draft, title: e.target.value })}
              />
            </div>
          )}
          {draft.org !== undefined && (
            <div className="prop-edit-field">
              <label htmlFor={`prop-org-${proposal.proposal_id}`}>소속</label>
              <input
                id={`prop-org-${proposal.proposal_id}`}
                className="input"
                value={draft.org || ''}
                onChange={(e) => setDraft({ ...draft, org: e.target.value })}
              />
            </div>
          )}
          {draft.period !== undefined && (
            <div className="prop-edit-field">
              <label htmlFor={`prop-period-${proposal.proposal_id}`}>기간</label>
              <input
                id={`prop-period-${proposal.proposal_id}`}
                className="input"
                value={draft.period || ''}
                onChange={(e) => setDraft({ ...draft, period: e.target.value })}
              />
            </div>
          )}
          {blockKeys.map((bk) => (
            <div className="prop-edit-field" key={bk}>
              <label htmlFor={`prop-blk-${proposal.proposal_id}-${bk}`}>{blockLabels[bk] || bk}</label>
              <textarea
                id={`prop-blk-${proposal.proposal_id}-${bk}`}
                className="textarea"
                rows={3}
                value={blocks[bk] || ''}
                onChange={(e) =>
                  setDraft({
                    ...draft,
                    blocks: { ...blocks, [bk]: e.target.value },
                  })
                }
              />
            </div>
          ))}
          {Array.isArray(draft.tags) && (
            <div className="prop-edit-field">
              <label htmlFor={`prop-tags-${proposal.proposal_id}`}>태그 (쉼표로 구분)</label>
              <TagsInput id={`prop-tags-${proposal.proposal_id}`} tags={draft.tags} onChange={(tags) => setDraft({ ...draft, tags })} />
            </div>
          )}
        </div>
      );
    }

    if (proposal.kind === 'v3-target-intel') {
      return (
        <div ref={editWrapRef}>
          <TargetIntelProposalEditor
            idPrefix={`prop-intel-${proposal.proposal_id}`}
            draft={draft}
            onChange={setDraft}
            sources={sources}
            report={liveNumbers as any}
            focusSection={intelFocusSection}
            focusIndex={intelFocusIndex}
            mode="proposal"
          />
        </div>
      );
    }

    if (proposal.kind === 'v3-resume-patch') {
      const bmap: Record<string, string[]> =
        draft.bullets_by_source && typeof draft.bullets_by_source === 'object' ? draft.bullets_by_source : {};
      return (
        <div className="prop-edit-stack" ref={editWrapRef}>
          {draft.headline !== undefined && (
            <div className="prop-edit-field">
              <label htmlFor={`prop-rhead-${proposal.proposal_id}`}>헤드라인</label>
              <input
                id={`prop-rhead-${proposal.proposal_id}`}
                className="input"
                value={draft.headline || ''}
                onChange={(e) => setDraft({ ...draft, headline: e.target.value })}
              />
            </div>
          )}
          {draft.summary !== undefined && (
            <div className="prop-edit-field">
              <label htmlFor={`prop-rsum-${proposal.proposal_id}`}>핵심 요약</label>
              <textarea
                id={`prop-rsum-${proposal.proposal_id}`}
                className="textarea"
                rows={3}
                value={draft.summary || ''}
                onChange={(e) => setDraft({ ...draft, summary: e.target.value })}
              />
            </div>
          )}
          {Array.isArray(draft.skills) && (
            <div className="prop-edit-field">
              <label htmlFor={`prop-rsk-${proposal.proposal_id}`}>핵심 역량 · 도구 (쉼표로 구분)</label>
              <TagsInput id={`prop-rsk-${proposal.proposal_id}`} tags={draft.skills} onChange={(skills) => setDraft({ ...draft, skills })} />
            </div>
          )}
          {Object.entries(bmap).map(([sid, lines]) => (
            <div className="prop-edit-field" key={sid}>
              <label htmlFor={`prop-rblt-${proposal.proposal_id}-${sid}`}>
                경험 불릿 · {sourceTitleMap[sid] || '연결된 경험'} (한 줄에 하나씩)
              </label>
              <textarea
                id={`prop-rblt-${proposal.proposal_id}-${sid}`}
                className="textarea"
                rows={Math.max(2, Math.min(6, (Array.isArray(lines) ? lines.length : 1) + 1))}
                value={listToLines(lines)}
                onChange={(e) =>
                  setDraft({
                    ...draft,
                    bullets_by_source: { ...bmap, [sid]: linesToList(e.target.value) },
                  })
                }
              />
            </div>
          ))}
        </div>
      );
    }

    if (proposal.kind === 'v3-portfolio-patch') {
      const projection = portfolioProjection(currentOutput?.content || {}, draft);
      const slides = projection.rows;
      // 이 장의 경험 첨부 그림만(서버 수락 조건). 이력서 전용·다른 경험·지원서 밖 그림은 고를 수 없다.
      const slideChoices = (sl: any) =>
        slideImageChoices(sources, imageScope, sl, { basis: basisSourceIds, forProposal: true });
      const updateSlide = (idx: number, patch: Record<string, any>) => {
        setDraft(editPortfolioChange(draft, idx, patch, projection.firstCover));
      };
      return (
        <div className="prop-edit-stack" ref={editWrapRef}>
          {projection.firstCover < 0 && draft.title !== undefined && (
            <div className="prop-edit-field">
              <label htmlFor={`prop-pt-${proposal.proposal_id}`}>포트폴리오 제목</label>
              <input
                id={`prop-pt-${proposal.proposal_id}`}
                className="input"
                value={draft.title || ''}
                onChange={(e) => setDraft({ ...draft, title: e.target.value })}
              />
            </div>
          )}
          {projection.firstCover < 0 && draft.subtitle !== undefined && (
            <div className="prop-edit-field">
              <label htmlFor={`prop-ps-${proposal.proposal_id}`}>부제</label>
              <input
                id={`prop-ps-${proposal.proposal_id}`}
                className="input"
                value={draft.subtitle || ''}
                onChange={(e) => setDraft({ ...draft, subtitle: e.target.value })}
              />
            </div>
          )}
          {slides.map((sl, i) => (
            <div className="prop-diff-row" key={sl.id || i}>
              <div className="prop-diff-label">
                {projection.positions[i]}장 · {getSlideDisplayName(sl, sourceTitleMap)}
              </div>
              <div className="prop-edit-field">
                <label htmlFor={`prop-slt-${proposal.proposal_id}-${i}`}>제목</label>
                <input
                  id={`prop-slt-${proposal.proposal_id}-${i}`}
                  className="input"
                  value={sl.title || ''}
                  onChange={(e) => updateSlide(i, { title: e.target.value })}
                />
              </div>
              <div className="prop-edit-field">
                <label htmlFor={`prop-sls-${proposal.proposal_id}-${i}`}>부제</label>
                <input
                  id={`prop-sls-${proposal.proposal_id}-${i}`}
                  className="input"
                  value={sl.subtitle || ''}
                  onChange={(e) => updateSlide(i, { subtitle: e.target.value })}
                />
              </div>
              <div className="prop-edit-field">
                <label htmlFor={`prop-sltag-${proposal.proposal_id}-${i}`}>꼬리표 (쉼표로 구분)</label>
                <TagsInput
                  id={`prop-sltag-${proposal.proposal_id}-${i}`}
                  tags={Array.isArray(sl.tags) ? sl.tags : []}
                  onChange={(tags) => updateSlide(i, { tags })}
                />
              </div>
              {sl.kind === 'project' && (
                <>
                  <div className="prop-edit-field">
                    <label htmlFor={`prop-slm-${proposal.proposal_id}-${i}`}>대표 성과</label>
                    <input
                      id={`prop-slm-${proposal.proposal_id}-${i}`}
                      className="input"
                      value={sl.metric || ''}
                      onChange={(e) => updateSlide(i, { metric: e.target.value })}
                    />
                  </div>
                  <div className="prop-edit-field">
                    <label htmlFor={`prop-sld-${proposal.proposal_id}-${i}`}>핵심 선택</label>
                    <input
                      id={`prop-sld-${proposal.proposal_id}-${i}`}
                      className="input"
                      value={sl.decision || ''}
                      onChange={(e) => updateSlide(i, { decision: e.target.value })}
                    />
                  </div>
                  <div className="prop-edit-field">
                    <label htmlFor={`prop-slb-${proposal.proposal_id}-${i}`}>핵심 줄 (한 줄에 하나씩)</label>
                    <textarea
                      id={`prop-slb-${proposal.proposal_id}-${i}`}
                      className="textarea"
                      rows={3}
                      value={listToLines(sl.bullets)}
                      onChange={(e) => updateSlide(i, { bullets: linesToList(e.target.value) })}
                    />
                  </div>
                  <div className="prop-edit-field">
                    <label htmlFor={`prop-slimg-${proposal.proposal_id}-${i}`}>그림</label>
                    <select
                      id={`prop-slimg-${proposal.proposal_id}-${i}`}
                      className="input"
                      value={sl.image_url || ''}
                      onChange={(e) => {
                        const nextUrl = e.target.value;
                        // 파일 이름을 설명으로 채우지 않는다. 직접 쓴 설명은 그대로 둔다.
                        updateSlide(i, {
                          image_url: nextUrl,
                          image_caption: captionAfterPick(nextUrl, sl.image_caption, attachmentNames),
                        });
                      }}
                    >
                      <option value="">그림 없음</option>
                      {slideChoices(sl).map((img) => (
                        <option key={img.id} value={img.url}>
                          {img.label}
                        </option>
                      ))}
                      {sl.image_url && !slideChoices(sl).some((img) => img.url === sl.image_url) && (
                        <option value={sl.image_url}>이 장에 쓸 수 없는 그림 · 제출할 때 제외</option>
                      )}
                    </select>
                  </div>
                  <div className="prop-edit-field">
                    <label htmlFor={`prop-slcap-${proposal.proposal_id}-${i}`}>그림 설명</label>
                    <input
                      id={`prop-slcap-${proposal.proposal_id}-${i}`}
                      className="input"
                      disabled={!!sl.image_url && !slideChoices(sl).some(img => img.url === sl.image_url)}
                      value={sl.image_url && !slideChoices(sl).some(img => img.url === sl.image_url) ? '' : sl.image_caption || ''}
                      onChange={(e) => updateSlide(i, { image_caption: e.target.value })}
                    />
                  </div>
                </>
              )}
            </div>
          ))}
        </div>
      );
    }

    return null;
  };

  return (
    // 고치는 동안에는 빈 곳을 눌러도 초점이 이 초안에 남아 Esc 가 듣는다
    <section ref={cardRef} tabIndex={editing ? -1 : undefined} className="prop-card shimmer-sweep" role="region" aria-label={`AI 초안 — ${cardTitle}`}>
      <div className="prop-head">
        <div>
          <div className="prop-title-row">
            <span className="prop-badge">
              <Sparkles size={12} aria-hidden="true" /> AI 초안
            </span>
            {isNew && <span className="pill">{proposal.data?.kind === 'credential' ? '이력 · 자격' : '경험'}</span>}
            <span className="prop-title">{cardTitle}</span>
            <ProposalModelTag agent={proposal.agent} model={proposal.model} />
          </div>
          <div className="prop-sub">
            {isNew
              ? [proposal.data?.org, proposal.data?.period].filter(Boolean).join(' · ')
              : '받기 전에는 아직 저장되지 않아요. 바뀐 내용을 확인하고 골라 주세요.'}
          </div>
        </div>

        {activity && <Activity label={activity} />}
        <div className="prop-actions" aria-busy={busy}>
          {!editing ? (
            <>
              <button
                type="button"
                className="prop-btn primary"
                disabled={busy}
                onClick={() => handleAction('accept')}
              >
                <Check size={13} aria-hidden="true" /> 받기
              </button>
              <button
                ref={editBtnRef}
                type="button"
                className="prop-btn"
                disabled={busy}
                onClick={() => {
                  setDraft(deepClone(proposal.data));
                  setEditing(true);
                }}
              >
                <Edit3 size={13} aria-hidden="true" /> 고쳐서 받기
              </button>
              <button
                type="button"
                className="prop-btn discard"
                disabled={busy}
                onClick={() => handleAction('discard')}
              >
                <X size={13} aria-hidden="true" /> 버리기
              </button>
            </>
          ) : (
            <>
              <button
                type="button"
                className="prop-btn primary"
                disabled={busy}
                onClick={() => handleAction('edit')}
              >
                <Check size={13} aria-hidden="true" /> 고친 대로 받기
              </button>
              <button
                type="button"
                className="prop-btn discard"
                disabled={busy}
                onClick={cancelEditing}
              >
                편집 취소
              </button>
            </>
          )}
        </div>
      </div>

      {proposal.same_title && (
        <p className="prop-notice">제목이 같은 카드가 이미 있어요: ‘{proposal.same_title}’. 받으면 한 장 더 생겨요.</p>
      )}

      {statusLine && <div role="status">{statusLine}</div>}
      {proposal.kind === 'v3-target-intel' && liveNumbers?.basis === 'intel' ? (
        <IntelCheckBadge
          report={liveNumbers}
          mode="proposal"
          busy={busy}
          onEditSection={(sec, idx) => {
            if (!editing) {
              setDraft(deepClone(proposal.data));
              setEditing(true);
            }
            setIntelFocusSection(sec);
            setIntelFocusIndex(idx ?? null);
          }}
        />
      ) : (
        <NumberCheckBadge
          report={liveNumbers}
          forDraft={proposal.kind === 'v3-resume-patch' || proposal.kind === 'v3-portfolio-patch'}
          unrecordedHint={isNew ? '이 초안이 가져온 원문 줄에는 없는 값이에요. 다른 일의 숫자가 섞였을 수 있으니 ‘원문에서 가져온 줄’과 견줘 보세요.' : undefined}
        />
      )}

      <MeaningNotes notes={proposal.meaning_notes} />
      <EvidenceReview proposal={proposal} before={currentOutput?.content} edited={changed} preview={editing ? draft : proposal.data} disabled={busy}/>
      {editing ? (
        <>
          {proposal.kind === 'v3-portfolio-patch' && (
            <details className="prop-edit-changes">
              <summary>받으면 바뀌는 내용</summary>
              <PortfolioProposalDiff currentContent={currentOutput?.content || {}} proposedData={draft}
                sourceTitleMap={sourceTitleMap} attachmentNameMap={attachmentNameMap} />
            </details>
          )}
          {renderEditor()}
        </>
      ) : proposal.kind === 'v3-portfolio-patch' ? (
        <PortfolioProposalDiff
          currentContent={currentOutput?.content || {}}
          proposedData={proposal.data || {}}
          sourceTitleMap={sourceTitleMap}
          attachmentNameMap={attachmentNameMap}
        />
      ) : isNew ? (
        <dl className="prop-new tab-enter">
          {diffRows.map((row) => (
            <div key={row.key}>
              <dt>{row.label}</dt>
              <dd>{row.after}</dd>
            </div>
          ))}
        </dl>
      ) : (
        <div className="prop-diff-list tab-enter">
          {diffRows.map((row) => (
            <div className="prop-diff-row" key={row.key}>
              <div className="prop-diff-label">{row.label}</div>
              <div className="prop-diff-grid">
                <div className="prop-diff-col">
                  <span className="prop-diff-tag">지금 글</span>
                  <div className={`prop-diff-val ${row.before ? '' : 'prop-diff-empty'}`}>
                    {row.before || '비어 있음'}
                  </div>
                </div>
                <div className="prop-diff-col">
                  <span className="prop-diff-tag after">제안 글</span>
                  <div className={`prop-diff-val after ${row.after ? '' : 'prop-diff-empty'}`}>
                    {row.after || '비어 있음'}
                  </div>
                </div>
              </div>
            </div>
          ))}
        </div>
      )}

      {isNew &&
        (proposal.data?.quote ? (
          <details className="split-lines">
            <summary>원문에서 가져온 줄</summary>
            <div className="split-lines-text">{proposal.data.quote}</div>
          </details>
        ) : (
          <p className="prop-notice">원문의 어느 줄에서 가져왔는지 알 수 없어요. 내용이 맞는지 직접 확인해 주세요.</p>
        ))}

      {editing && (
        <div className="prop-footer">
          <span className="prop-edit-note">Esc 키를 누르면 편집을 취소할 수 있어요.</span>
          <button
            type="button"
            className="prop-btn discard"
            disabled={busy}
            onClick={cancelEditing}
          >
            편집 취소
          </button>
          <button
            type="button"
            className="prop-btn primary"
            disabled={busy}
            onClick={() => handleAction('edit')}
          >
            <Check size={13} aria-hidden="true" /> 고친 대로 받기
          </button>
        </div>
      )}
    </section>
  );
};

export const ProposalCard: React.FC<Props> = (props) => {
  const { proposal, onDecided } = props;
  return (
    <CardBoundary
      resetKey={proposal.proposal_id}
      message="이 AI 초안은 모양이 달라 카드로 보여 드릴 수 없어요."
      onDiscard={async () => {
        const res = await proposalsApi.decide({
          scope_key: proposal.scope_key,
          message_id: proposal.message_id,
          proposal_id: proposal.proposal_id,
          action: 'discard',
        });
        await onDecided('discard', res);
      }}
    >
      <ProposalCardBody {...props} />
    </CardBoundary>
  );
};
