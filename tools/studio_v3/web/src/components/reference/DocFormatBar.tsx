import { ScopedAiPicker } from '../ScopedAiPicker';
import { Activity } from '../motion/Activity';
// 작성실의 구성 고르기 한 줄: 가상 구성 예시 여섯, 실제 레퍼런스, AI 회사 맞춤 추천을 한곳에 둔다.
import { useEffect, useId, useRef, useState } from 'react';
import { BookOpen, Sparkles, X } from 'lucide-react';
import type { ApplicationLevel } from '../../types';
import { DocReferencePicker } from './DocReferencePicker';
import {
  docLayoutLabel, isDocRefChoice, readDocReference, useDocCompanyStyles,
  type DocReferenceDetail,
} from './docReferenceApi';
import { DocumentExamples, safeErrorText } from './DocumentExamples';
import { loadFormats } from './referenceApi';
import { useSavedSelection } from './useSavedSelection';
import './DocFormatBar.css';

export interface DocFormatBarProps {
  kind: 'resume' | 'portfolio';
  /** '' | 가상 예시 id | `docref:` 토큰 */
  selected: string;
  version?: string;
  applicationLevel?: ApplicationLevel;
  company?: string;
  role?: string;
  targetId?: string;
  disabled?: boolean;
  researchLocked?: boolean;
  showAiPicker?: boolean;
  hasSources: boolean;
  hasPendingProposals: boolean;
  onSelect: (choice: string) => Promise<string | void>;
  onRequestDraft: () => void;
}

const UNNAMED = new Set(['', '회사 미정', '회사미정', '새 기업']);
const LEVEL_SYNC: Partial<Record<ApplicationLevel, string>> = {
  entry: '신입 맞춤 연동',
  experienced: '경력 맞춤 연동',
};
const STEP_LIMIT = 5;

type Loaded = { choice: string; detail?: DocReferenceDetail };

export function DocFormatBar({
  kind, selected, version, applicationLevel = '', company = '', role = '', targetId = '',
  disabled = false, researchLocked = false, showAiPicker = true, hasSources, hasPendingProposals, onSelect, onRequestDraft,
}: DocFormatBarProps) {
  const trayId = useId();
  const isRef = isDocRefChoice(selected);
  const [pickerOpen, setPickerOpen] = useState(false);
  const [loaded, setLoaded] = useState<Loaded | null>(null);
  const [attempt, setAttempt] = useState(0);
  const [saving, setSaving] = useState<string | null>(null);
  const [error, setError] = useState('');
  const savingRef = useRef(false);

  const named = !UNNAMED.has(company.normalize('NFC').trim());
  const advice = useDocCompanyStyles({
    kind, company: named ? company : '', role, career_level: applicationLevel, target_id: targetId,
  });
  const trayOpen = named && advice.on && !!advice.result;

  useEffect(() => {
    setError('');
    if (!isRef) return;
    const ctl = new AbortController();
    setLoaded(null);
    readDocReference('', selected, ctl.signal).then(
      (detail) => { if (!ctl.signal.aborted) setLoaded({ choice: selected, detail }); },
      () => { if (!ctl.signal.aborted) setLoaded({ choice: selected }); },
    );
    return () => ctl.abort();
  }, [selected, isRef, attempt]);

  // 앞서 고른 레퍼런스의 정보가 잠깐이라도 새 선택의 것처럼 보이지 않게 한다
  const current = loaded?.choice === selected ? loaded : null;
  const detail = current?.detail;

  const canWrite = hasSources && !researchLocked && !hasPendingProposals;
  const action = canWrite ? '이 구성으로 초안 쓰기' : '이 구성 선택';
  const afterSelection = useSavedSelection(selected, version, disabled || !canWrite, onRequestDraft,
    () => setError('서류나 선택이 달라져 요청을 멈췄어요. 지금 구성을 확인해 주세요.'));
  const save = async (choice: string) => {
    const revision = await onSelect(choice);
    if (canWrite && choice) afterSelection(choice, revision);
  };
  const apply = async (choice: string) => {
    if (savingRef.current) return false;
    savingRef.current = true;
    setSaving(choice);
    setError('');
    try {
      await save(choice);
      return true;
    } catch (e) {
      setError(safeErrorText(e, choice ? '구성을 적용하지 못했어요. 다시 시도해 주세요.' : '선택을 해제하지 못했어요. 다시 시도해 주세요.'));
      return false;
    } finally {
      savingRef.current = false;
      setSaving(null);
    }
  };
  const locked = disabled || saving !== null;
  const openPicker = () => { setError(''); setPickerOpen(true); };
  const steps = detail?.blueprint?.steps || [];

  return (
    <div className="document-example-bar dfb">
      {isRef && (
        <section className="dfb-strip" aria-label="선택한 실제 레퍼런스" aria-busy={!current}>
          <div className="dfb-strip-main">
            <div className="dfb-strip-head">
              <strong>{detail?.title || '선택한 실제 레퍼런스'}</strong>
              {detail?.career_level_label && <span className="dfb-badge is-level">{detail.career_level_label}</span>}
              {detail && <span className="dfb-badge">{detail.layout_label || docLayoutLabel(kind, detail.layout_type)}</span>}
              <span className="dfb-badge is-quiet">비식별 원문 1편 + 설계도 참고 · 복제 차단</span>
            </div>
            {!current && <Activity label="구성 정보를 불러오고 있어요." />}
            {current && !detail && (
              <p role="status">
                구성 정보를 불러오지 못했어요. 선택은 그대로 있어요.{' '}
                <button type="button" className="dfb-link" onClick={() => setAttempt((n) => n + 1)}>다시 불러오기</button>
              </p>
            )}
            {detail?.blueprint?.summary_line && <p>{detail.blueprint.summary_line}</p>}
            {steps.length > 0 && (
              <ol className="dfb-flow" aria-label={kind === 'resume' ? '섹션 순서' : '슬라이드 순서'}>
                {steps.slice(0, STEP_LIMIT).map((step, i) => <li key={i}>{step}</li>)}
                {steps.length > STEP_LIMIT && <li className="is-more">외 {steps.length - STEP_LIMIT}개</li>}
              </ol>
            )}
          </div>
          <div className="dfb-strip-actions">
            <button type="button" className="btn sm" disabled={locked} onClick={openPicker}>다른 레퍼런스 고르기</button>
            <button type="button" className="btn sm ghost" disabled={locked} onClick={() => void apply('')}>
              {saving === '' ? <Activity variant="button" label="해제하는 중" /> : <><X size={14} aria-hidden="true" />선택 해제</>}
            </button>
          </div>
        </section>
      )}

      <div className="dfb-row">
        {targetId && showAiPicker && !pickerOpen && <ScopedAiPicker scopeKey={`target:${targetId}`} disabled={locked || advice.busy} />}
        {!isRef && (
          <>
            <DocumentExamples kind={kind} selected={selected} load={loadFormats} onSelect={save} draftOnSelect={canWrite} disabled={locked} />
            <button type="button" className="btn sm" disabled={locked} onClick={openPicker}>
              <BookOpen size={14} aria-hidden="true" />실제 레퍼런스 고르기
            </button>
          </>
        )}
        {named && (
          <button
            type="button"
            className="btn sm"
            aria-expanded={trayOpen}
            aria-controls={trayOpen ? trayId : undefined}
            disabled={locked || advice.busy}
            onClick={() => {
              if (trayOpen) advice.show(false);
              else if (advice.result && !advice.stale) advice.show(true);
              else void advice.run();
            }}
          >
            {advice.busy ? <Activity variant="button" label="추천받는 중" /> : <><Sparkles size={14} aria-hidden="true" />AI 회사 맞춤 추천</>}
          </button>
        )}
        {LEVEL_SYNC[applicationLevel] && (
          <span className="dfb-badge is-level" title="지원서에 정해 둔 신입 · 경력 구분에 맞춰 레퍼런스와 추천을 보여 줘요.">
            {LEVEL_SYNC[applicationLevel]}
          </span>
        )}
        {!!selected && !hasPendingProposals && (hasSources
          ? <button type="button" className="btn sm accent dfb-draft" disabled={locked || researchLocked} onClick={onRequestDraft}>
              이 구성으로 초안 부탁하기
            </button>
          : <span className="dfb-hint dfb-draft">내 경험을 먼저 골라 주세요.</span>)}
      </div>

      {error && <p className="dfb-error" role="alert">{error}</p>}
      {named && advice.message && <p className="dfb-error" role="alert">{advice.message}</p>}

      {trayOpen && advice.result && (
        <section className="dfb-tray" id={trayId} aria-label={`${advice.company} 맞춤 추천`}>
          <header>
            <div className="dfb-strip-head">
              <strong>{advice.company} 맞춤 추천</strong>
              {advice.result.preferred_layout && (
                <span className="dfb-badge">추천 구성 · {docLayoutLabel(kind, advice.result.preferred_layout)}</span>
              )}
            </div>
            <button type="button" className="btn sm ghost" onClick={() => advice.show(false)}>추천 접기</button>
          </header>
          {advice.result.company_style_brief && <p className="dfb-brief">{advice.result.company_style_brief}</p>}
          {advice.stale && (
            <p role="status">
              추천 조건이나 AI 설정이 바뀌었어요.{' '}
              <button type="button" className="dfb-link" disabled={locked || advice.busy} onClick={() => void advice.run()}>
                지금 조건으로 다시 추천받기
              </button>
            </p>
          )}
          {advice.result.items.length > 0 ? (
            <ol className="dfb-picks">
              {advice.result.items.slice(0, 3).map((item) => (
                <li key={item.choice}>
                  <div>
                    <div className="dfb-strip-head">
                      <strong>{item.title}</strong>
                      <span className="dfb-badge is-level">{item.career_level_label}</span>
                      <span className="dfb-badge">{item.layout_label || docLayoutLabel(kind, item.layout_type)}</span>
                    </div>
                    {item.ai_reason && <p>{item.ai_reason}</p>}
                    {item.blueprint?.summary_line && <p className="dfb-summary">{item.blueprint.summary_line}</p>}
                    {item.ai_focus_tip && <p className="dfb-tip"><b>살릴 점</b> {item.ai_focus_tip}</p>}
                  </div>
                  <button
                    type="button"
                    className="btn sm"
                    aria-label={`${item.title} · ${action}`}
                    disabled={locked || item.choice === selected}
                    onClick={async () => { if (await apply(item.choice)) advice.show(false); }}
                  >
                    {item.choice === selected ? '적용됨' : saving === item.choice ? <Activity variant="button" label="저장 중" /> : action}
                  </button>
                </li>
              ))}
            </ol>
          ) : <p role="status">지금 조건에 맞는 레퍼런스를 찾지 못했어요. 실제 레퍼런스에서 직접 골라 보세요.</p>}
        </section>
      )}

      {pickerOpen && (
        <DocReferencePicker
          inline={false}
          kind={kind}
          applicationLevel={applicationLevel}
          company={company}
          role={role}
          targetId={targetId}
          selectedChoice={isRef ? selected : ''}
          actionText={action}
          // 실패해도 창을 닫아야 막대에 적은 까닭이 창 뒤에 가려지지 않는다
          onSelect={async (picked) => { await apply(picked.choice); setPickerOpen(false); }}
          onClose={() => setPickerOpen(false)}
        />
      )}
    </div>
  );
}
