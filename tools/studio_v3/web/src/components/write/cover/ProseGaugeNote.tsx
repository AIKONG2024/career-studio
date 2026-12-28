import React from 'react';
import { ChevronRight, Sparkles } from 'lucide-react';
import type { SimilarityReport } from '../types';
import './ProseGaugeNote.css';

interface Props {
  report?: SimilarityReport | null | undefined;
  busy?: boolean;
  /** 벗어난 점만 다듬어 달라고 부탁해요. 없으면 단추를 보이지 않아요 */
  onRefine?: () => void;
}

/** AI 초안의 말투가 AI가 나오기 전 합격 글과 얼마나 가까운지. 글은 서버가 이 컴퓨터 안에서만 세요 */
export const ProseGaugeNote: React.FC<Props> = ({ report, busy = false, onRefine }) => {
  if (!report) return null;
  const gaps = (report.gaps || []).slice(0, 3);
  return (
    <details className="gauge-note">
      <summary>
        <ChevronRight size={13} aria-hidden="true" className="gauge-note-arrow" />
        <span>{report.display_label || 'AI 이전 합격 글과 말투 견주기'}</span>
        <span className={`pill ${report.passed ? 'pill-ok' : 'pill-warn'}`}>
          {report.score}점 · {report.status_label || (report.passed ? '그때 글의 범위 안' : '다듬어 볼 점 있음')}
        </span>
      </summary>
      <div className="gauge-note-body">
        {report.disclaimer && <p>{report.disclaimer}</p>}
        <ul className="gauge-note-axes" aria-label="갈래마다 점수">
          {report.axes.map((ax) => (
            <li key={ax.id} className={ax.max > 0 && ax.score / ax.max < 0.7 ? 'is-low' : undefined}>
              <strong>{ax.label}</strong> {ax.score}/{ax.max}
              {ax.note && ax.note !== '범위 안' ? ` · ${ax.note}` : ''}
            </li>
          ))}
        </ul>
        {gaps.length > 0 && (
          <ul className="gauge-note-gaps" aria-label="벗어난 점">
            {gaps.map((g) => (
              <li key={g}>{g}</li>
            ))}
          </ul>
        )}
        {!report.passed && gaps.length > 0 && onRefine && (
          <button type="button" className="btn sm" disabled={busy} onClick={onRefine}>
            <Sparkles size={13} aria-hidden="true" /> 이 점만 다듬기 부탁
          </button>
        )}
      </div>
    </details>
  );
};
