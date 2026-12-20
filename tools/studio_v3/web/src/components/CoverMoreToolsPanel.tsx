import React, { useId, useState } from 'react';
import {
  ChevronDown,
  ChevronRight,
  GitCompare,
  SlidersHorizontal,
  Sparkles,
  ThumbsUp,
} from 'lucide-react';
import type { RlhfProfile } from '../types';
import type { CompareStats } from '../types_decisions';
import { StyleTypePicker } from './StyleTypePicker';
import './CoverMoreToolsPanel.css';

export interface AppealStopOption {
  value: 0 | 25 | 50 | 75 | 100;
  label: string;
  short: string;
  hint: string;
}

export interface RhythmScoreSummary {
  score: number;
  passed: boolean;
  display_label?: string;
  status_label?: string;
  disclaimer?: string;
  axes: { id: string; label: string; score: number; max: number; note: string }[];
  gaps?: string[];
}

interface Props {
  outputId: string;
  questionTitle: string;
  streaming: boolean;
  hasCoverText: boolean;
  planSaved: boolean;
  appealLevel: 0 | 25 | 50 | 75 | 100;
  appealStops: readonly AppealStopOption[];
  onAppealChange: (next: number) => void;
  selectedStyleId: string;
  onSelectStyle: (styleTypeId: string) => void;
  compareStats?: CompareStats | null;
  onRequestAbDrafts: () => void;
  onRequestPlanVsBaseline: () => void;
  onRequestPolishText: () => void;
  pendingSimilarity?: RhythmScoreSummary | null;
  onRequestRefineGaps?: () => void;
  sentenceMode: boolean;
  onToggleSentenceMode: () => void;
  rlhfProfile?: RlhfProfile | null;
}

export const CoverMoreToolsPanel: React.FC<Props> = ({
  outputId,
  questionTitle,
  streaming,
  hasCoverText,
  planSaved,
  appealLevel,
  appealStops,
  onAppealChange,
  selectedStyleId,
  onSelectStyle,
  compareStats,
  onRequestAbDrafts,
  onRequestPlanVsBaseline,
  onRequestPolishText,
  pendingSimilarity,
  onRequestRefineGaps,
  sentenceMode,
  onToggleSentenceMode,
  rlhfProfile,
}) => {
  const [open, setOpen] = useState(false);
  const appealRangeId = useId();
  const activeAppeal = appealStops.find((s) => s.value === appealLevel) || appealStops[2];

  const activeTags: string[] = [];
  if (appealLevel !== 50) activeTags.push(`어필 ${appealLevel}`);
  if (selectedStyleId) activeTags.push('호흡 참고 적용 중');
  if (sentenceMode) activeTags.push('문장별 평가 중');

  const rhythmTitle = pendingSimilarity?.display_label || '합격 글과 문장 호흡 견주기';
  const rhythmStatus =
    pendingSimilarity?.status_label ||
    (pendingSimilarity
      ? pendingSimilarity.score >= 75
        ? '참고 범위 안'
        : '다듬어 볼 점 있음'
      : '');
  const rhythmDisclaimer =
    pendingSimilarity?.disclaimer ||
    '합격 글의 문단·문장 호흡과 견준 참고 수치예요. 표절이나 합불 판정이 아니에요.';

  return (
    <section className="more-tools-wrap" aria-label="더 보기 보조 도구">
      <button
        type="button"
        className="more-tools-toggle"
        aria-expanded={open}
        onClick={() => setOpen((v) => !v)}
      >
        <span className="more-tools-toggle-left">
          {open ? <ChevronDown size={15} aria-hidden="true" /> : <ChevronRight size={15} aria-hidden="true" />}
          <span>더 보기</span>
          {activeTags.map((tg) => (
            <span key={tg} className="pill pill-accent">
              {tg}
            </span>
          ))}
        </span>
        <span className="more-tools-sub">
          어필 강도 · 두 초안 비교 · 호흡 견주기 · 문장 평가 · 겉모양 참고
        </span>
      </button>

      {open && (
        <div className="more-tools-body">
          {/* 1. 어필 강도 */}
          <div className="more-section">
            <div className="more-sec-head">
              <label htmlFor={appealRangeId} className="more-sec-title">
                <SlidersHorizontal size={13} aria-hidden="true" />
                어필 강도
              </label>
              <span className={`pill ${appealLevel === 100 ? 'pill-warn' : appealLevel >= 50 ? 'pill-accent' : ''}`}>
                {activeAppeal.value} · {activeAppeal.label}
              </span>
            </div>
            <div className="more-sec-desc">
              초안의 어필 세기를 0(담백)부터 100(최대 강조)까지 정해요. 지금 설정: {activeAppeal.hint}
            </div>
            <input
              id={appealRangeId}
              type="range"
              className="more-appeal-range"
              min={0}
              max={100}
              step={25}
              value={appealLevel}
              disabled={streaming}
              onChange={(e) => onAppealChange(Number(e.target.value))}
            />
            <div className="more-appeal-ticks" role="group" aria-label="어필 강도 5단계 선택">
              {appealStops.map((st) => (
                <button
                  key={st.value}
                  type="button"
                  disabled={streaming}
                  aria-pressed={appealLevel === st.value}
                  className={`more-appeal-tick ${appealLevel === st.value ? 'is-active' : ''}`}
                  onClick={() => onAppealChange(st.value)}
                >
                  {st.value} {st.short}
                </button>
              ))}
            </div>
          </div>

          {/* 2. 초안 두 가지 비교 · 견주기 (L-147 구분) */}
          <div className="more-section">
            <div className="more-sec-head">
              <h3 className="more-sec-title">
                <GitCompare size={13} aria-hidden="true" />
                초안 두 가지로 비교 · 견주기
              </h3>
            </div>
            <div className="more-compare-grid">
              <div className="more-compare-card">
                <div>
                  <div className="more-compare-title">같은 재료로 두 초안 (A/B 비교)</div>
                  <div className="more-compare-hint">
                    같은 경험과 계획으로 ‘경험 직서형’과 ‘판단 강조형’ 두 초안을 나란히 받아 골라요.
                  </div>
                </div>
                <button
                  type="button"
                  className="more-tools-btn"
                  disabled={streaming}
                  onClick={onRequestAbDrafts}
                >
                  <Sparkles size={13} aria-hidden="true" /> A/B 두 초안 받기
                </button>
              </div>

              <div className="more-compare-card">
                <div>
                  <div className="more-compare-title">계획 방식과 지금 방식 견주기</div>
                  <div className="more-compare-hint">
                    저장한 계획대로 쓴 글과 계획 없이 쓴 글을 이름 가리고 나란히 견줘요(두 번 써서 1~2분 걸려요).
                  </div>
                  {!planSaved && (
                    <div className="more-compare-hint" style={{ marginTop: 4, fontWeight: 700 }}>
                      쓰기 전 계획을 먼저 저장하면 쓸 수 있어요.
                    </div>
                  )}
                  {compareStats?.summary && (
                    <div className="more-compare-hint" style={{ marginTop: 4, fontWeight: 700, color: 'var(--ink)' }}>
                      {compareStats.summary}
                    </div>
                  )}
                </div>
                <button
                  type="button"
                  className="more-tools-btn"
                  disabled={streaming || !planSaved}
                  onClick={onRequestPlanVsBaseline}
                >
                  <GitCompare size={13} aria-hidden="true" /> 두 방식 견주기
                </button>
              </div>
            </div>
          </div>

          {/* 3. 합격 글과 문장 호흡 견주기 (L-148) */}
          <div className="more-section">
            <div className="more-sec-head">
              <h3 className="more-sec-title">{rhythmTitle}</h3>
              {pendingSimilarity && (
                <span className={`pill ${pendingSimilarity.score >= 75 ? 'pill-ok' : 'pill-warn'}`}>
                  {pendingSimilarity.score}점 · {rhythmStatus}
                </span>
              )}
            </div>
            <div className="more-sec-desc">{rhythmDisclaimer}</div>
            {pendingSimilarity && pendingSimilarity.axes && pendingSimilarity.axes.length > 0 ? (
              <>
                <div className="more-rhythm-axes">
                  {pendingSimilarity.axes.map((ax) => (
                    <span
                      key={ax.id}
                      title={ax.note}
                      style={{ color: ax.score / ax.max < 0.7 ? 'var(--warn)' : undefined }}
                    >
                      <strong>{ax.label}</strong> {ax.score}/{ax.max}
                    </span>
                  ))}
                </div>
                {pendingSimilarity.gaps && pendingSimilarity.gaps.length > 0 && (
                  <div className="more-rhythm-gaps">
                    {pendingSimilarity.gaps.slice(0, 2).map((g, gi) => (
                      <div key={gi}>· {g}</div>
                    ))}
                  </div>
                )}
                {pendingSimilarity.score < 80 && onRequestRefineGaps && (
                  <button
                    type="button"
                    className="more-tools-btn"
                    disabled={streaming}
                    onClick={onRequestRefineGaps}
                  >
                    <Sparkles size={13} aria-hidden="true" /> 부족한 점 다듬기 부탁
                  </button>
                )}
              </>
            ) : (
              <div className="more-sec-desc">
                AI 초안을 받으면 문단·문장 호흡과 견준 참고 수치가 여기에 나와요.
              </div>
            )}
          </div>

          {/* 4. 문장별 평가 · 사람 말투 다듬기 */}
          <div className="more-section">
            <div className="more-sec-head">
              <h3 className="more-sec-title">
                <ThumbsUp size={13} aria-hidden="true" />
                문장별 평가 · 말투 다듬기
              </h3>
              {rlhfProfile?.active && (
                <span className="pill pill-ok">
                  내 문체 취향 반영 중 (문체 고르기 {rlhfProfile.corpus.liked_count}건 · 초안 {rlhfProfile.draft.total_count}건)
                </span>
              )}
            </div>
            <div className="more-sec-desc">
              문장마다 좋음·어색함을 표시해 다음 초안 말투에 반영하거나, 지금 쓴 글의 어색한 말투만 자연스럽게 다듬을 수 있어요.
            </div>
            <div className="more-action-row">
              <button
                type="button"
                className={`more-tools-btn ${sentenceMode ? 'is-active' : ''}`}
                disabled={!hasCoverText}
                onClick={onToggleSentenceMode}
              >
                <ThumbsUp size={13} aria-hidden="true" />
                {sentenceMode ? '편집으로 돌아가기' : '문장별 👍/👎 켜기'}
              </button>
              <button
                type="button"
                className="more-tools-btn"
                disabled={streaming || !hasCoverText}
                onClick={onRequestPolishText}
              >
                <Sparkles size={13} aria-hidden="true" /> 사람 말투로 다듬기
              </button>
            </div>
          </div>

          {/* 5. 겉모양 참고 (문단 · 문장 호흡 참고, L-161) */}
          <div className="more-section">
            <div className="more-sec-head">
              <h3 className="more-sec-title">겉모양 참고 · 문단과 문장 호흡 (선택)</h3>
              {selectedStyleId && <span className="pill pill-accent">적용 중</span>}
            </div>
            <StyleTypePicker
              outputId={outputId}
              questionTitle={questionTitle}
              selectedId={selectedStyleId}
              disabled={streaming}
              embedded
              onSelect={onSelectStyle}
            />
          </div>
        </div>
      )}
    </section>
  );
};
