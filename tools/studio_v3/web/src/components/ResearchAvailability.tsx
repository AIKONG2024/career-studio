import React from 'react';
import { Info } from 'lucide-react';
import { req } from '../api';

export type BrowserName = 'Aside' | 'Chrome' | 'Edge' | '';

export function browserName(value: {browser?: string; aside_available?: boolean}): BrowserName {
  return value.browser === 'Chrome' || value.browser === 'Edge' || value.browser === 'Aside'
    ? value.browser : value.aside_available ? 'Aside' : '';
}

export async function checkResearchBrowser(signal?: AbortSignal): Promise<BrowserName> {
  return browserName(await req<{browser?: string; aside_available: boolean}>('GET', '/targets/from-url', undefined, signal));
}

export const ResearchAvailability: React.FC<{ manualEntry?: boolean }> = ({ manualEntry = false }) => (
  <section className="panel" role="status" style={{ background: 'var(--soft-bg)', gap: 6, padding: '12px 14px' }}>
    <strong style={{ display: 'flex', alignItems: 'center', gap: 6, fontSize: 13 }}>
      <Info size={14} aria-hidden="true" /> 공고를 읽을 브라우저를 찾지 못했어요
    </strong>
    <div style={{ fontSize: 12.5, color: 'var(--soft)', lineHeight: 1.6 }}>
      {manualEntry ? '아래 직접 입력을 열고 회사 이름과 공고 본문을 넣어 주세요. 입력한 공고 주소도 함께 저장돼요.' :
        '공고 원문이나 공개 기업 자료를 직접 붙여 넣어 분석할 수 있어요. OpenDART를 연결하면 공시와 재무 자료도 받을 수 있어요.'}
    </div>
    <details style={{ fontSize: 12.5, color: 'var(--soft)', lineHeight: 1.6 }}>
      <summary style={{ cursor: 'pointer' }}>링크로 공고를 읽고 기업 자료를 자동으로 찾으려면</summary>
      Aside와 명령줄 도구(aside), Chrome, Edge 중 하나를 설치한 뒤 다시 시도해 주세요.
      Aside를 설치했는데도 이 안내가 뜨면 PATH에 실행 폴더를 추가하거나 JASO_ASIDE에 실행 파일 경로를 지정하고 스튜디오를 다시 여세요.
    </details>
  </section>
);

const purposeNames: Record<string, string> = {
  finance: '재무·실적', business: '사업구조·IR', strategy: '최신 전략·직무',
};

export const ResearchPriorityNote: React.FC<{ priorities: unknown }> = ({ priorities }) => {
  if (!Array.isArray(priorities) || priorities.length !== 3 || new Set(priorities).size !== 3 ||
      !priorities.every(value => typeof value === 'string' && Object.prototype.hasOwnProperty.call(purposeNames, value))) return null;
  return (
    <p style={{ margin: 0, fontSize: 12.5, color: 'var(--soft)' }}>
      공고 판독에서 AI가 선택한 공개 기업 자료 조사 우선순위 · {priorities.map(purpose => purposeNames[purpose]).join(' → ')}
    </p>
  );
};
