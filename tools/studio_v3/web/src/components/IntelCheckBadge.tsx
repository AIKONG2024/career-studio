import React, { useState } from 'react';
import { AlertTriangle, Check, CheckCircle2, ChevronDown, ChevronRight, Edit3, RotateCcw } from 'lucide-react';
import type { IntelCheckReport, IntelEditSection, IntelUnrecordedDetail } from '../api_intel_check';
import type { NumberCheckReport } from '../types_proposals';
import './NumberCheckBadge.css';
import './NumberCheckExtra.css';
import { Activity } from './motion/Activity';
import { IntelQuoteCheck } from './IntelQuoteCheck';

interface Props {
  report: NumberCheckReport;
  mode?: 'proposal' | 'dashboard';
  busy?: boolean;
  /** 확인 표시를 저장하는 중 */
  marking?: boolean;
  onEditSection?: (section: IntelEditSection, itemIndex?: number | null) => void;
  onConfirmNumber?: (shown: string) => void;
  onConfirmDisclosure?: (title: string, date?: string) => void;
  onResetAcknowledged?: () => void;
}

// 기업 분석 AI 초안의 숫자와 공시 줄을 모아 둔 기업 자료 · 공고와 맞춰 본 결과(서버의 intel_check.py).
// 막지 않고 알리기만 한다. 같은 숫자가 같은 내용에 붙어 있는지는 보지 못한다.
export const IntelCheckBadge: React.FC<Props> = (props) => (
  <>
    <IntelQuoteCheck report={props.report as IntelCheckReport} />
    <IntelFactCheck {...props} />
  </>
);

const IntelFactCheck: React.FC<Props> = ({
  report,
  mode = 'proposal',
  busy = false,
  marking = false,
  onEditSection,
  onConfirmNumber,
  onConfirmDisclosure,
  onResetAcknowledged,
}) => {
  const [open, setOpen] = useState(false);

  const irep = report as IntelCheckReport;
  const numTotal = report.found?.length ?? 0;
  const matched = report.matched_count ?? 0;
  const unfound = report.unrecorded ?? [];
  const rawDetails = Array.isArray(irep.unrecorded_details) ? irep.unrecorded_details : [];
  const details: IntelUnrecordedDetail[] =
    rawDetails.length > 0
      ? rawDetails
      : unfound.map((shown) => ({
          shown,
          where: '기업 분석 초안',
          sentence: shown,
          edit_section: 'company_summary' as IntelEditSection,
          item_index: null,
        }));
  const discTotal = report.disclosures_total ?? 0;
  const discUnfound = report.disclosures_unfound ?? [];
  const discMismatch = report.disclosures_mismatch ?? [];
  const ackCount = irep.acknowledged_count ?? 0;
  const ackNums = Array.isArray(irep.acknowledged_numbers) ? irep.acknowledged_numbers : [];
  const ackDiscs = Array.isArray(irep.acknowledged_disclosures) ? irep.acknowledged_disclosures : [];

  const UNCHECKED_SCOPE_NOTE =
    '회사 개요와 직무 핵심만 맞춰 봐요. 지원 전략과 공고 풀이 칸은 보지 않으니 직접 확인해 주세요.';

  if (report.no_pool) {
    if (numTotal === 0 && discTotal === 0) return null;
    return (
      <div className="num-check-box" role="status" aria-live="polite">
        <div className="num-check-bar">
          <span className="num-check-summary">
            <AlertTriangle size={14} aria-hidden="true" />
            <span>모아 둔 기업 자료가 없어서 숫자와 공시를 맞춰 보지 못했어요</span>
          </span>
        </div>
        <div className="num-check-scope-note">{UNCHECKED_SCOPE_NOTE}</div>
      </div>
    );
  }
  if (numTotal === 0 && discTotal === 0 && ackCount === 0) return null;

  const allOk = report.total_flagged <= 0;
  const parts: string[] = [];
  if (mode === 'dashboard') {
    if (unfound.length > 0) parts.push(`모아 둔 자료에서 못 찾은 숫자 ${unfound.length}개`);
    if (discUnfound.length > 0) parts.push(`못 찾은 공시 ${discUnfound.length}개`);
    if (discMismatch.length > 0) parts.push(`날짜와 주소가 다른 공시 ${discMismatch.length}개`);
  } else {
    if (numTotal > 0) parts.push(`숫자 ${numTotal}개 가운데 ${matched}개는 모아 둔 자료에 있어요`);
    if (unfound.length > 0) parts.push(`못 찾은 숫자 ${unfound.length}개`);
    if (discUnfound.length > 0) parts.push(`못 찾은 공시 ${discUnfound.length}개`);
    if (discMismatch.length > 0) parts.push(`날짜와 주소가 다른 공시 ${discMismatch.length}개`);
  }

  let okSummary = '';
  if (allOk) {
    if (ackCount > 0) {
      const matchedDisc = Math.max(0, discTotal - ackDiscs.length);
      const matchedSubject =
        matched > 0 && matchedDisc > 0
          ? `숫자 ${matched}개와 공시 ${matchedDisc}개`
          : matched > 0
          ? `숫자 ${matched}개`
          : matchedDisc > 0
          ? `공시 ${matchedDisc}개`
          : '';
      okSummary = matchedSubject
        ? `${matchedSubject}가 모아 둔 자료에 있고, 나머지 ${ackCount}개는 직접 확인했어요. 같은 숫자가 같은 내용에 붙어 있는지는 보지 못해요.`
        : `${ackCount}개 항목을 직접 확인했어요. 같은 숫자가 같은 내용에 붙어 있는지는 보지 못해요.`;
    } else if (numTotal > 0 && discTotal > 0) {
      okSummary = `숫자 ${numTotal}개와 공시 ${discTotal}개가 모아 둔 자료에 있어요. 같은 숫자가 같은 내용에 붙어 있는지는 보지 못해요.`;
    } else if (numTotal > 0) {
      okSummary = `숫자 ${numTotal}개가 모아 둔 자료에 있어요. 같은 숫자가 같은 내용에 붙어 있는지는 보지 못해요.`;
    } else {
      okSummary = `공시 ${discTotal}개가 모아 둔 자료에 있어요. 같은 숫자가 같은 내용에 붙어 있는지는 보지 못해요.`;
    }
  }
  const summary = allOk ? okSummary : parts.join(' · ');
  const matchedList = (report.found ?? []).filter(
    (n) => !unfound.includes(n) && !ackNums.includes(n)
  );

  return (
    <div className={`num-check-box${allOk ? ' ok' : ''}`} role="status" aria-live="polite">
      <div className="num-check-bar">
        <span className="num-check-summary">
          {allOk ? <CheckCircle2 size={14} aria-hidden="true" /> : <AlertTriangle size={14} aria-hidden="true" />}
          <span>{summary}</span>
          {marking && <Activity live={false} label="확인 표시 저장 중" />}
        </span>
        <button type="button" className="num-check-toggle" aria-expanded={open} onClick={() => setOpen((v) => !v)}>
          {open ? <ChevronDown size={13} aria-hidden="true" /> : <ChevronRight size={13} aria-hidden="true" />}
          {open ? '접기' : allOk ? '어떻게 맞춰 봤는지 보기' : '무엇인지 보기'}
        </button>
      </div>

      {open && (
        <div className="num-check-details">
          {details.length > 0 && (
            <div className="num-check-group">
              <div className="num-check-group-title">모아 둔 자료에서 못 찾은 숫자 ({details.length}개)</div>
              <ul className="intel-ctx-list">
                {details.map((item, idx) => (
                  <li key={`${item.shown}-${idx}`} className="intel-ctx-item">
                    <div className="intel-ctx-top">
                      <div className="intel-ctx-head">
                        <span className="num-check-chip">{item.shown}</span>
                        <span className="intel-ctx-where">{item.where}</span>
                      </div>
                      {(onEditSection || onConfirmNumber) && (
                        <div className="intel-ctx-actions">
                          {onEditSection && (
                            <button
                              type="button"
                              className="intel-action-btn"
                              disabled={busy}
                              onClick={() => onEditSection(item.edit_section, item.item_index)}
                            >
                              <Edit3 size={12} aria-hidden="true" /> 이 칸 고치기
                            </button>
                          )}
                          {onConfirmNumber && (
                            <button
                              type="button"
                              className="intel-action-btn"
                              disabled={busy}
                              onClick={() => onConfirmNumber(item.shown)}
                            >
                              <Check size={12} aria-hidden="true" /> 확인했어요
                            </button>
                          )}
                        </div>
                      )}
                    </div>
                    <div className="intel-ctx-sentence">{item.sentence}</div>
                  </li>
                ))}
              </ul>
              <div className="num-check-hint">
                AI가 계산했거나 다른 데서 가져온 값일 수 있어요. 자소서에 쓰기 전에 공시나 회사 자료에서 확인해 보세요.
              </div>
            </div>
          )}

          {discUnfound.length > 0 && (
            <div className="num-check-group">
              <div className="num-check-group-title">모아 둔 자료에서 못 찾은 공시 ({discUnfound.length}개)</div>
              <ul className="intel-ctx-list">
                {discUnfound.map((d, idx) => (
                  <li key={`${d.title}-${idx}`} className="intel-ctx-item">
                    <div className="intel-ctx-top">
                      <div className="intel-ctx-head">
                        <span className="intel-ctx-where">
                          {d.title}
                          {d.date ? ` (${d.date})` : ''}
                        </span>
                      </div>
                      {(onEditSection || onConfirmDisclosure) && (
                        <div className="intel-ctx-actions">
                          {onEditSection && (
                            <button
                              type="button"
                              className="intel-action-btn"
                              disabled={busy}
                              onClick={() => onEditSection('disclosures', null)}
                            >
                              <Edit3 size={12} aria-hidden="true" /> 공시 칸 고치기
                            </button>
                          )}
                          {onConfirmDisclosure && (
                            <button
                              type="button"
                              className="intel-action-btn"
                              disabled={busy}
                              onClick={() => onConfirmDisclosure(d.title, d.date)}
                            >
                              <Check size={12} aria-hidden="true" /> 확인했어요
                            </button>
                          )}
                        </div>
                      )}
                    </div>
                  </li>
                ))}
              </ul>
            </div>
          )}

          {discMismatch.length > 0 && (
            <div className="num-check-group">
              <div className="num-check-group-title">적은 날짜와 주소의 날이 다른 공시 ({discMismatch.length}개)</div>
              <ul className="intel-ctx-list">
                {discMismatch.map((d, idx) => (
                  <li key={`${d.title}-${idx}`} className="intel-ctx-item">
                    <div className="intel-ctx-top">
                      <div className="intel-ctx-head">
                        <span className="intel-ctx-where">{d.title}</span>
                      </div>
                      {(onEditSection || onConfirmDisclosure) && (
                        <div className="intel-ctx-actions">
                          {onEditSection && (
                            <button
                              type="button"
                              className="intel-action-btn"
                              disabled={busy}
                              onClick={() => onEditSection('disclosures', null)}
                            >
                              <Edit3 size={12} aria-hidden="true" /> 공시 칸 고치기
                            </button>
                          )}
                          {onConfirmDisclosure && (
                            <button
                              type="button"
                              className="intel-action-btn"
                              disabled={busy}
                              onClick={() => onConfirmDisclosure(d.title, d.date)}
                            >
                              <Check size={12} aria-hidden="true" /> 확인했어요
                            </button>
                          )}
                        </div>
                      )}
                    </div>
                    <div className="intel-ctx-sentence">
                      적은 날 {d.date}, 주소의 공시는 {d.url_date}에 낸 것
                    </div>
                  </li>
                ))}
              </ul>
              <div className="num-check-hint">주소를 누르면 다른 공시가 열릴 수 있어요.</div>
            </div>
          )}

          {ackCount > 0 && (
            <div className="num-check-group">
              <div className="intel-editor-sec-head">
                <div className="num-check-group-title">직접 확인을 마친 항목 ({ackCount}개)</div>
                {onResetAcknowledged && (
                  <button
                    type="button"
                    className="intel-action-btn"
                    disabled={busy}
                    onClick={onResetAcknowledged}
                  >
                    <RotateCcw size={12} aria-hidden="true" /> 확인 표시 되돌리기
                  </button>
                )}
              </div>
              <div className="num-check-chips">
                {ackNums.map((num, idx) => (
                  <span key={`ack-n-${num}-${idx}`} className="num-check-chip-neutral">
                    {num}
                  </span>
                ))}
                {ackDiscs.map((dk, idx) => (
                  <span key={`ack-d-${dk}-${idx}`} className="num-check-chip-neutral">
                    {dk.replace('|', ' · ')}
                  </span>
                ))}
              </div>
            </div>
          )}

          {allOk && matchedList.length > 0 && (
            <div className="num-check-group">
              <div className="num-check-group-title">모아 둔 자료에서 찾은 숫자 ({matchedList.length}개)</div>
              <div className="num-check-chips">
                {matchedList.map((num, idx) => (
                  <span key={`ok-n-${num}-${idx}`} className="num-check-chip-neutral">
                    {num}
                  </span>
                ))}
              </div>
            </div>
          )}

          <div className="num-check-hint">
            두 자리 이상인 숫자와 날짜, 공시 줄을 이 지원할 곳에 모아 둔 기업 자료({report.pool_count ?? 0}건)와 공고에서
            찾아봤어요. 이 컴퓨터 안에서만 맞춰 보고 AI를 더 부르지 않아요. 같은 숫자가 있어도 같은 내용에 붙어 있는지는 보지 못해요.
          </div>
        </div>
      )}

      <div className="num-check-scope-note">{UNCHECKED_SCOPE_NOTE}</div>
    </div>
  );
};
