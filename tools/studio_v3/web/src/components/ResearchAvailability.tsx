import React from 'react';
import { Info, Link2 } from 'lucide-react';
import { req } from '../api';

export type BrowserName = 'Aside' | 'Chrome' | 'Edge' | '';

export function browserName(value: {browser?: string; aside_available?: boolean}): BrowserName {
  return value.browser === 'Chrome' || value.browser === 'Edge' || value.browser === 'Aside'
    ? value.browser : value.aside_available ? 'Aside' : '';
}

export async function checkResearchBrowser(signal?: AbortSignal): Promise<BrowserName> {
  return browserName(await req<{browser?: string; aside_available: boolean}>('GET', '/targets/from-url', undefined, signal));
}

const box: React.CSSProperties = { background: 'var(--soft-bg)', gap: 6, padding: '12px 14px' };
const line: React.CSSProperties = { fontSize: 12.5, color: 'var(--soft)', lineHeight: 1.6 };

/** 브라우저가 하나도 없는 컴퓨터에서 회사 자료를 넣는 방법 */
export const NO_BROWSER_HELP = '이 컴퓨터에서 Chrome이나 Edge를 찾지 못해 웹 페이지는 읽지 못해요. 글을 복사해 넣거나 PDF 주소를 넣어 주세요. Chrome이나 Edge를 설치하면 회사 소개나 IR 주소도 읽어 와요.';

/** 웹 검색을 대신 해 주는 Aside 가 없는 컴퓨터에서, 지금 할 수 있는 방법을 알려요. onAddUrl 이 없으면 공고를 넣는 화면이에요. */
export const ResearchAvailability: React.FC<{ browser?: BrowserName; hasDartKey?: boolean; onAddUrl?: () => void }> = ({ browser = '', hasDartKey, onAddUrl }) => (
  <section className="panel" role="status" style={box}>
    <strong style={{ display: 'flex', alignItems: 'center', gap: 6, fontSize: 13 }}>
      <Info size={14} aria-hidden="true" />
      {!onAddUrl ? '공고를 읽을 브라우저를 찾지 못했어요' : browser ? '연결한 AI 웹검색과 브라우저로 자료를 모아요' : '연결한 AI 웹검색과 직접 추가 자료로 조사해요'}
    </strong>
    <div style={line}>
      {onAddUrl
        ? `${browser ? 'Aside가 없어도 연결한 AI의 웹 검색 도구로 공개 기업 자료를 대신 찾고, 회사 소개나 IR 주소를 붙여 넣으면 브라우저로 원문까지 읽어 와요.' : `Aside가 없어도 연결한 AI의 웹 검색 도구로 공개 기업 자료를 대신 찾아요. ${NO_BROWSER_HELP}`} ${
          hasDartKey ? '공시는 넣어 둔 OpenDART 인증키로 받아요.' : '공시는 ‘⚙ 설정’에 무료 OpenDART 인증키를 넣으면 받아요.'}`
        : '아래 직접 입력을 열고 회사 이름과 공고 본문을 넣어 주세요. 입력한 공고 주소도 함께 저장돼요.'}
    </div>
    {onAddUrl && (
      <div>
        <button type="button" className="fix4b-btn" onClick={onAddUrl}>
          <Link2 size={13} aria-hidden="true" /> {browser ? '주소로 읽어 오기' : '내가 찾은 자료 더하기'}
        </button>
      </div>
    )}
    <details style={line}>
      <summary style={{ cursor: 'pointer', minHeight: 24 }}>{browser ? '더 깊은 브라우저 자동 수집을 쓰려면' : '링크로 공고를 읽고 더 깊은 브라우저 자동 수집을 쓰려면'}</summary>
      {!browser && 'Chrome이나 Edge를 설치하면 공고 링크와 넣은 주소를 읽어요. '}
      Aside와 명령줄 도구(aside)를 설치하면 DART·KIND·공식 IR 원문까지 브라우저로 직접 심층 수집해요.
      Aside를 설치했는데도 이 안내가 뜨면 PATH에 실행 폴더를 추가하거나 JASO_ASIDE에 명령줄 도구의 경로(앱 본체가 아니에요)를 지정하고 스튜디오를 다시 여세요.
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
