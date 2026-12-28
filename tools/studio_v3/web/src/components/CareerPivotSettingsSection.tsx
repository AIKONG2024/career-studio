import React from 'react';
import { ArrowRightLeft } from 'lucide-react';
import './CareerPivotSettingsSection.css';

export interface CareerPivotState {
  current_role: string;
  target_role: string;
}

export type SettingsWithCareerPivot = {
  career_pivot?: Partial<CareerPivotState>;
};

export function normalizeCareerPivot(raw?: Partial<CareerPivotState> | null): CareerPivotState {
  return {
    current_role: String(raw?.current_role || ''),
    target_role: String(raw?.target_role || ''),
  };
}

interface Props {
  value: CareerPivotState;
  onChange: (next: CareerPivotState) => void;
}

export const CareerPivotSettingsSection: React.FC<Props> = ({ value, onChange }) => {
  const cur = value.current_role.trim();
  const tgt = value.target_role.trim();
  const active = Boolean(cur && tgt && cur.replace(/\s+/g, '').toLowerCase() !== tgt.replace(/\s+/g, '').toLowerCase());

  return (
    <section className="cp-section" aria-labelledby="cp-section-heading">
      <div className="cp-head">
        <span id="cp-section-heading" className="cp-title">
          <ArrowRightLeft size={14} aria-hidden="true" className="cp-icon" />
          직무 전환 설정 (선택)
        </span>
        <span className={`cp-badge ${active ? 'is-on' : ''}`}>
          {active ? '직무 전환 안내 켜짐' : '비어 있음 · 일반 기준'}
        </span>
      </div>

      <p className="cp-desc">
        직무를 바꿀 때만 적어 주세요. 신입·경력 구분과 별개로, 지원 직무가 아래에 적은 직무와 같은 자소서에만 적용해요.
      </p>

      <div className="cp-grid">
        <div className="cp-field">
          <label htmlFor="cp-current-role" className="cp-label">
            내 직무 (지금까지 한 일)
          </label>
          <input
            id="cp-current-role"
            className="input cp-input"
            value={value.current_role}
            maxLength={120}
            onChange={(e) => onChange({ ...value, current_role: e.target.value })}
            placeholder="예: 오프라인 영업, 모바일 앱 개발"
          />
        </div>
        <div className="cp-field">
          <label htmlFor="cp-target-role" className="cp-label">
            바꾸려는 직무 (지원하려는 일)
          </label>
          <input
            id="cp-target-role"
            className="input cp-input"
            value={value.target_role}
            maxLength={120}
            onChange={(e) => onChange({ ...value, target_role: e.target.value })}
            placeholder="예: 서비스 기획"
          />
        </div>
      </div>

      {active && (
        <div className="cp-active-note">
          <strong>{tgt}</strong> 지원 시 <strong>{cur}</strong> 경험을 참고해요. 전송 전 자료 목록에서 ‘직무 전환 설정’을 뺄 수 있어요.
        </div>
      )}
    </section>
  );
};
