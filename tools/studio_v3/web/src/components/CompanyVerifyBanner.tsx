import React from 'react';
import { AlertTriangle, Eye, Plus } from 'lucide-react';
import './CompanyVerifyBanner.css';

export interface CompanyVerifyInfo {
  needs_confirm?: boolean;
  status?: 'ok' | 'no_results' | 'homonym' | 'possible_mismatch';
  headline?: string;
  message?: string;
  reasons?: string[];
  candidates?: string[];
}

interface Props {
  verify?: CompanyVerifyInfo | null;
  sourcesOpen: boolean;
  onOpenSources: () => void;
  onOpenAdder?: () => void;
  disabled?: boolean;
}

export const CompanyVerifyBanner: React.FC<Props> = ({
  verify,
  sourcesOpen,
  onOpenSources,
  onOpenAdder,
  disabled,
}) => {
  if (!verify || !verify.needs_confirm) return null;

  const reasons = Array.isArray(verify.reasons) ? verify.reasons.filter(Boolean) : [];
  const candidates = Array.isArray(verify.candidates) ? verify.candidates.filter(Boolean) : [];

  return (
    <div
      className="cv-banner"
      role="alert"
      aria-live="polite"
      aria-label="회사 일치 여부 확인 안내"
    >
      <div className="cv-banner-head">
        <AlertTriangle size={16} className="cv-banner-icon" aria-hidden="true" />
        <strong className="cv-banner-title">
          {verify.headline || '이 회사가 맞는지 확인해 주세요'}
        </strong>
        <span className="cv-banner-badge">확인 필요</span>
      </div>

      {verify.message && <p className="cv-banner-msg">{verify.message}</p>}

      {candidates.length > 0 && (
        <div className="cv-banner-cands" aria-label="함께 잡힌 비슷한 회사 이름 후보">
          <span className="cv-banner-cands-label">
            비슷한 이름 후보 (정식 회사 이름을 확인해 주세요):
          </span>
          <div className="cv-banner-chips">
            {candidates.map((c, idx) => (
              <span key={`${idx}-${c}`} className="cv-banner-chip">
                {c}
              </span>
            ))}
          </div>
        </div>
      )}

      {reasons.length > 0 && (
        <ul className="cv-banner-reasons">
          {reasons.map((r, idx) => (
            <li key={`${idx}-${r}`}>{r}</li>
          ))}
        </ul>
      )}

      <div className="cv-banner-actions">
        {!sourcesOpen && (
          <button
            type="button"
            className="cv-banner-btn"
            onClick={onOpenSources}
          >
            <Eye size={13} aria-hidden="true" /> 모아 둔 출처 펼쳐서 확인하기
          </button>
        )}
        {onOpenAdder && (
          <button
            type="button"
            className="cv-banner-btn primary"
            disabled={disabled}
            onClick={onOpenAdder}
          >
            <Plus size={13} aria-hidden="true" /> 내가 찾은 자료 더하기
          </button>
        )}
      </div>
    </div>
  );
};
