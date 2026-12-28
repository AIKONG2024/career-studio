import React from 'react';
import { Link2, RefreshCw, TriangleAlert } from 'lucide-react';
import type { CollectedBundle } from '../types';
import { type BrowserName, NO_BROWSER_HELP } from './ResearchAvailability';

/** 이 지원할 곳에서 쓸 수 있는 자료 수(다른 회사로 보인 것은 빼고). */
export const usableSources = (collected?: CollectedBundle | null): number =>
  (collected?.sources || []).filter((s) => !s?.other_company && !s?.outdated).length;

/** 마지막 모으기에서 아무것도 못 얻었을 때. 까닭과 바로 할 수 있는 일을 한곳에서 알려요. */
export const IntelEmptyNotice: React.FC<{
  collected?: CollectedBundle | null;
  /** 분석 초안을 이미 받은 곳이면 분석 단추는 내지 않아요 */
  analyzed?: boolean;
  busy?: boolean;
  /** 이 컴퓨터가 웹을 읽는 것. 아직 모르면 비어 있어요. Aside 가 아니면 못 모은 것이 아니라 주소를 넣을 차례예요 */
  browser?: BrowserName;
  hasDartKey?: boolean;
  onAddSource: () => void;
  onRetry: () => void;
  onAnalyze: () => void;
}> = ({ collected, analyzed, busy, browser, hasDartKey, onAddSource, onRetry, onAnalyze }) => {
  if (!collected?.empty_reason) return null;
  const kept = collected.kept_previous || 0;
  const usable = usableSources(collected);
  const nothing = usable === 0;
  if (browser !== undefined && browser !== 'Aside' && !nothing) return null;   // 넣은 자료로 이어서 하면 돼요
  return (
    <section className="panel intel-empty" role="status" style={{ gap: 8 }}>
      <strong style={{ display: 'inline-flex', alignItems: 'center', gap: 6, fontSize: 15 }}>
        <TriangleAlert size={15} aria-hidden="true" style={{ color: 'var(--warn)', flexShrink: 0 }} />
        {kept ? '새 자료는 모으지 못했어요' : nothing ? '아직 모은 기업 자료가 없어요' : '새로 모은 자료가 없어요'}
      </strong>
      <span style={{ fontSize: 13 }}>{collected.empty_reason}{kept ? ' 전에 모은 자료는 그대로 두었어요.' : nothing ? '' : ` 넣어 둔 자료 ${usable}건은 그대로 있어요.`}</span>
      {!kept && (
        <span style={{ fontSize: 13, color: 'var(--soft)' }}>
          {browser === '' ? NO_BROWSER_HELP
            : '회사 소개나 IR 주소를 ‘주소로 읽어 오기’에 붙여 넣으면 글과 숫자가 ‘모아 둔 기업 자료’에 들어와요. 읽지 못하는 곳은 글을 복사해 넣을 수 있어요.'}
        </span>
      )}
      {!collected.opendart_has_key && !hasDartKey && (
        <span style={{ fontSize: 13, color: 'var(--soft)' }}>‘⚙ 설정’에 무료 OpenDART 인증키를 넣으면, 공시를 내는 회사는 공시와 3개년 실적을 공식 숫자로 받아요.</span>
      )}
      {nothing && !analyzed && !busy && (
        <>
          <span style={{ fontSize: 13 }}>공고만으로도 분석할 수 있어요.</span>
          <div style={{ display: 'flex', gap: 8, flexWrap: 'wrap' }}>
            <button type="button" className="fix4b-btn" onClick={onAddSource}>
              <Link2 size={13} aria-hidden="true" /> {browser === '' ? '내가 찾은 자료 더하기' : '주소로 읽어 오기'}
            </button>
            <button type="button" className="fix4b-btn" onClick={onRetry}>
              <RefreshCw size={12} aria-hidden="true" /> 다시 모으기
            </button>
            <button type="button" className="btn solid" onClick={onAnalyze}>공고만으로 분석하기</button>
          </div>
        </>
      )}
    </section>
  );
};
