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
        지금 직무에서 다른 직무로 옮기는 중일 때만 적어 주세요. 비워 두면 직무 전환 규칙을 따로 넣지 않아요.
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
            placeholder="예: 서비스 기획, 데이터 분석"
          />
        </div>
      </div>

      {active && (
        <div className="cp-active-note">
          자소서를 쓸 때 <strong>{cur}</strong> 경험에서 <strong>{tgt}</strong> 직무로 이어지는 접점을 함께 참고해요.
        </div>
      )}
    </section>
  );
};
