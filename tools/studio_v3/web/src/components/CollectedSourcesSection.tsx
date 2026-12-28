import React, { useState } from 'react';
import { AlertTriangle, ChevronDown, ChevronRight, Globe, Plus, Trash2 } from 'lucide-react';
import { deleteUserIntelSource } from '../api_target_extra';
import type { CollectedBundle } from '../types';
import { Activity } from './motion/Activity';
import { UserIntelAdder } from './UserIntelAdder';
import { CompanyVerifyBanner } from './CompanyVerifyBanner';
import { IntelSkippedNotice } from './IntelSkippedNotice';
import { SourceDates } from './SourceDates';
import { DartTable } from './DartTable';
import type { BrowserName } from './ResearchAvailability';
import './TargetsExtra.css';

interface CollectedSourceEntry {
  id?: string;
  kind: string;
  title: string;
  url?: string;
  chars?: number;
  snippet?: string;
  user_added?: boolean;
  other_company?: boolean;
  other_company_note?: string;
  published_at?: string;
  fetched_at?: string;
  body_excerpt?: string;
  official_section?: string;
  previous?: boolean;
  outdated?: boolean;
  confirmed_home?: boolean;
  file?: string;
  via?: string;
  /** cited · sent · excluded. 없으면 보냈다고 말하지 않아요 */
  analysis_state?: string;
  /** 분석에 쓰려고 추린 대목(4,200자 이내) */
  analysis_excerpt?: string;
}

/** 보이는 발췌의 끝. 분석에 가는 대목의 길이와 같아요 */
export const EXCERPT_MAX = 4200;

const isWeb = (url?: string) => /^https?:\/\//i.test((url || '').trim());

/** 어디서 온 자료인지. 근거가 되는 칸이 없으면 넘겨짚지 않고 빈 값을 줘요 */
export function sourceOrigin(s: CollectedSourceEntry): string {
  if (s.user_added || s.kind === '내가 넣은 자료') return '직접 추가';
  if (s.kind === 'OpenDART') return '공시 API';
  if (s.confirmed_home || (s.official_section || '').trim()) return '확인한 회사 페이지';
  if (s.via === 'ai_web_search') return /\.txt$/i.test(s.file || '') ? '외부 원문' : '검색 요약';
  if (s.kind === 'DART' || s.kind === 'KIND') return '검색 요약';
  if (typeof s.file === 'string' && isWeb(s.url)) return /\.txt$/i.test(s.file) ? '외부 원문' : '검색 요약';
  return '';
}

/** 모은 상태와 분석에 쓰인 상태. 받은 값이 있을 때만 말해요 */
export function sourceMarks(s: CollectedSourceEntry): { label: string; tone: '' | 'ok' | 'warn' }[] {
  const marks: { label: string; tone: '' | 'ok' | 'warn' }[] = [];
  if (s.outdated) marks.push({ label: '이전 직무 자료 · 분석에서 뺐어요', tone: 'warn' });
  else if (s.previous) marks.push({ label: '이전에 확인한 자료', tone: '' });
  const state = s.outdated ? '' : s.analysis_state;
  if (state === 'cited') marks.push({ label: '이번 분석에 인용', tone: 'ok' });
  else if (state === 'sent') marks.push({ label: '이번 분석에 전달', tone: '' });
  else if (state === 'excluded') marks.push({ label: '분석에서 뺐어요', tone: 'warn' });
  return marks;
}

/** 읽을 수 있게 보일 발췌. 분석용으로 추린 대목이 있으면 그것을, 없으면 모은 발췌를 보여요 */
export function sourceExcerpt(s: CollectedSourceEntry): { label: string; text: string; cut: boolean } | null {
  const picked = (s.analysis_excerpt || '').trim();
  const raw = picked || (s.body_excerpt || '').trim();
  if (!raw) return null;
  const text = raw.slice(0, EXCERPT_MAX);
  const cut = raw.length > EXCERPT_MAX || (typeof s.chars === 'number' && s.chars > raw.length);
  const label = picked
    ? s.analysis_state === 'cited' || s.analysis_state === 'sent' ? '분석에 보낸 대목' : '분석에 쓸 대목'
    : '모아 둔 발췌';
  return { label, text, cut };
}

interface Props {
  collected: CollectedBundle | null | undefined;
  open: boolean;
  onToggle: () => void;
  targetId?: string;
  disabled?: boolean;
  showAdder?: boolean;
  onToggleAdder?: () => void;
  /** 바뀔 때마다 자료 더하기를 '주소로 읽어 오기' 갈래로 열어요 */
  urlAsk?: number;
  company?: string;
  browser?: BrowserName;
  /** 3개년 실적 표가 빈 까닭을 여기서 알릴지(기업 분석이 있으면 위의 안내가 말해요) */
  dartHint?: boolean;
  onReload?: () => Promise<void>;
  onNotify?: (msg: string, isErr?: boolean) => void;
}

export const CollectedSourcesSection: React.FC<Props> = ({
  collected,
  open,
  onToggle,
  targetId,
  disabled,
  showAdder,
  onToggleAdder,
  urlAsk,
  company,
  browser,
  dartHint,
  onReload,
  onNotify,
}) => {
  const [deletingId, setDeletingId] = useState<string | null>(null);
  const rawList: CollectedSourceEntry[] = Array.isArray(collected?.sources) ? (collected!.sources as CollectedSourceEntry[]) : [];
  const extraSuspects: CollectedSourceEntry[] = Array.isArray((collected as any)?.other_company_sources)
    ? ((collected as any).other_company_sources as CollectedSourceEntry[])
    : [];

  const matched = rawList.filter((s) => !s.other_company);
  const userAddedCount = matched.filter((s) => Boolean(s.user_added || s.kind === '내가 넣은 자료')).length;
  const suspects = [...extraSuspects, ...rawList.filter((s) => Boolean(s.other_company))];

  const handleDeleteUserSource = async (entry: CollectedSourceEntry) => {
    if (!targetId || !entry.id || deletingId) return;
    if (!window.confirm(`내가 넣은 자료 '${entry.title}' 항목을 지울까요?`)) return;
    setDeletingId(entry.id);
    try {
      await deleteUserIntelSource(targetId, entry.id);
      if (onReload) await onReload();
      onNotify?.('내가 넣은 자료를 지웠어요.');
    } catch (e: any) {
      onNotify?.(e?.message || '자료를 지우지 못했어요.', true);
    } finally {
      setDeletingId(null);
    }
  };

  return (
    <div id="sec-collected-sources" style={{ border: '1px solid var(--rule-strong)' }}>
      <div
        className="pane-head"
        style={{
          display: 'flex',
          justifyContent: 'space-between',
          alignItems: 'center',
          gap: 8,
          flexWrap: 'wrap',
          border: 0,
        }}
      >
        <button
          type="button"
          style={{
            flex: '1 1 260px',
            border: 0,
            background: 'transparent',
            cursor: 'pointer',
            textAlign: 'left',
            display: 'inline-flex',
            alignItems: 'center',
            gap: 6,
            padding: '4px 0',
            minHeight: 28,
            color: 'var(--ink)',
          }}
          aria-expanded={open}
          onClick={onToggle}
        >
          {open ? <ChevronDown size={15} aria-hidden="true" /> : <ChevronRight size={15} aria-hidden="true" />}
          <Globe size={14} aria-hidden="true" />
          <strong style={{ fontSize: 13, display: 'inline-flex', alignItems: 'center', gap: 6, flexWrap: 'wrap' }}>
            <span>모아 둔 기업 자료 ({matched.length}건)</span>
            {userAddedCount > 0 && (
              <span className="pill pill-ok" style={{ fontSize: 12 }}>
                내가 넣은 자료 {userAddedCount}건
              </span>
            )}
            {suspects.length > 0 && (
              <span className="pill pill-warn" style={{ fontSize: 12 }}>
                다른 회사 추정 {suspects.length}건 제외됨
              </span>
            )}
          </strong>
        </button>

        {targetId && onToggleAdder && (
          <button
            type="button"
            className="fix4b-btn"
            disabled={disabled}
            aria-expanded={Boolean(showAdder)}
            onClick={onToggleAdder}
          >
            <Plus size={13} aria-hidden="true" />
            {showAdder ? '자료 더하기 닫기' : '내가 찾은 자료 더하기'}
          </button>
        )}
      </div>

      <IntelSkippedNotice count={collected?.unsafe_skipped} note={collected?.opendart_note} pdfs={collected?.pdf_skipped} />

      <DartTable data={collected?.dart_table} />
      {dartHint && collected && !collected.dart_table && !collected.opendart_enabled && !collected.opendart_has_key && !collected.empty_reason && (
        <p style={{ margin: 0, padding: '8px 16px', borderTop: '1px solid var(--rule)', fontSize: 13, color: 'var(--soft)' }}>
          ‘⚙ 설정’에 무료 OpenDART 인증키를 넣고 자료를 모으면, 공시를 내는 회사는 3개년 실적을 공식 숫자로 받아요.
        </p>
      )}

      <CompanyVerifyBanner
        // 못 모은 까닭은 위의 안내가 말해요. 같은 말을 여기서 되풀이하지 않아요
        verify={(collected as any)?.empty_reason && (collected as any)?.company_verify?.status === 'no_results'
          ? undefined : (collected as any)?.company_verify}
        sourcesOpen={open}
        onOpenSources={onToggle}
        onOpenAdder={targetId && onToggleAdder && !showAdder ? onToggleAdder : undefined}
        disabled={disabled}
      />

      {showAdder && targetId && onReload && onNotify && (
        <div style={{ padding: '12px 16px', borderTop: '1px solid var(--rule)' }}>
          <UserIntelAdder
            key={targetId}
            targetId={targetId}
            company={company}
            collected={collected}
            browser={browser}
            urlAsk={urlAsk}
            disabled={disabled}
            onAdded={onReload}
            onNotify={onNotify}
            onClose={onToggleAdder}
          />
        </div>
      )}

      {open && (
        <div style={{ padding: '12px 16px', borderTop: '1px solid var(--rule)', display: 'flex', flexDirection: 'column', gap: 12 }}>
          {matched.length === 0 ? (
            <div style={{ fontSize: 12.5, color: 'var(--soft)' }}>
              아직 모아 둔 기업 자료가 없어요. 위쪽 ‘내가 찾은 자료 더하기’에 {browser === '' ? '찾은 글이나 파일을 넣어 둘 수 있어요.' : '회사 소개나 IR 주소를 넣으면 읽어 와요. 글이나 파일도 넣어 둘 수 있어요.'}
            </div>
          ) : (
            <div style={{ display: 'flex', flexDirection: 'column', gap: 6 }}>
              {matched.map((s, i) => {
                const isUser = Boolean(s.user_added || s.kind === '내가 넣은 자료');
                const origin = sourceOrigin(s);
                const marks = sourceMarks(s);
                const excerpt = sourceExcerpt(s);
                // 서버의 분류 키는 주소 옆에 드러내지 않는다. 자료 종류에 메뉴 이름이 이미 있다.
                const section = /[가-힣]/.test(s.official_section || '') ? s.official_section?.trim() : '';
                return (
                  <div
                    key={s.id || `m-${i}`}
                    className={`collected-row${s.outdated ? ' is-outdated' : ''}`}
                    style={{
                      fontSize: 12,
                      padding: '8px 10px',
                      background: isUser ? 'var(--ok-soft)' : 'var(--soft-bg)',
                      border: isUser ? '1px solid var(--ok)' : '1px solid var(--rule)',
                    }}
                  >
                  <div className="collected-row-main">
                    <div style={{ display: 'flex', alignItems: 'center', gap: 6, minWidth: 0, flexWrap: 'wrap' }}>
                      <span className={isUser ? 'pill pill-ok' : 'pill'}>
                        {isUser ? '내가 넣은 자료' : s.kind}
                      </span>
                      {origin && !isUser && <span className="collected-origin">{origin}{section ? ` · ${section}` : ''}</span>}
                      <span
                        style={{
                          fontWeight: isUser ? 700 : 500,
                          overflow: 'hidden',
                          textOverflow: 'ellipsis',
                          whiteSpace: 'nowrap',
                          maxWidth: 520,
                        }}
                        title={s.title}
                      >
                        {s.title}
                      </span>
                      {typeof s.chars === 'number' && s.chars > 0 && (
                        <span style={{ color: 'var(--soft)', fontSize: 12 }}>({s.chars.toLocaleString()}자)</span>
                      )}
                      <SourceDates published={s.published_at} received={s.fetched_at} />
                    </div>
                    <div style={{ display: 'inline-flex', alignItems: 'center', gap: 6, flexShrink: 0 }}>
                      {isWeb(s.url) && (
                        <a href={s.url} target="_blank" rel="noreferrer" style={{ fontSize: 12 }}>
                          열기 ↗
                        </a>
                      )}
                      {isUser && s.id && targetId && (
                        <button
                          type="button"
                          className="fix4b-btn"
                          disabled={disabled || Boolean(deletingId)}
                          aria-busy={deletingId === s.id}
                          aria-label={`내가 넣은 자료 ${s.title} 삭제`}
                          onClick={() => void handleDeleteUserSource(s)}
                        >
                          {deletingId === s.id ? <Activity variant="button" label="삭제 중" /> : <><Trash2 size={12} aria-hidden="true" /> 삭제</>}
                        </button>
                      )}
                    </div>
                  </div>
                  {marks.length > 0 && (
                    <div className="collected-marks">
                      {marks.map((m) => (
                        <span key={m.label} className={`pill${m.tone ? ` pill-${m.tone}` : ''}`}>{m.label}</span>
                      ))}
                    </div>
                  )}
                  {excerpt && (
                    <details className="collected-excerpt">
                      <summary>{excerpt.label} 보기 ({excerpt.text.length.toLocaleString()}자)</summary>
                      <p tabIndex={0} role="region" aria-label={`${s.title} ${excerpt.label}`}>{excerpt.text}</p>
                      {excerpt.cut && (isWeb(s.url)
                        ? <a href={s.url} target="_blank" rel="noreferrer">전체 글은 원문에서 봐요 ↗</a>
                        : <span>앞부분만 보여요.</span>)}
                    </details>
                  )}
                  </div>
                );
              })}
            </div>
          )}

          {suspects.length > 0 && (
            <div
              role="region"
              aria-label="이 회사의 자료가 아닐 수 있어요"
              style={{
                border: '1px solid var(--warn)',
                background: 'var(--warn-soft)',
                padding: '10px 12px',
                display: 'flex',
                flexDirection: 'column',
                gap: 6,
              }}
            >
              <div style={{ display: 'flex', alignItems: 'center', gap: 6, fontSize: 12.5, fontWeight: 700, color: 'var(--ink)' }}>
                <AlertTriangle size={14} aria-hidden="true" style={{ color: 'var(--warn)', flexShrink: 0 }} />
                <span>이 회사의 자료가 아닐 수 있어요 ({suspects.length}건)</span>
              </div>
              <div style={{ fontSize: 12, color: 'var(--soft)' }}>
                제목이나 본문에서 회사 이름을 찾지 못해 기업 분석 요약과 위쪽 공시 바로가기에서 뺐어요.
              </div>
              {suspects.map((s, i) => (
                <div
                  key={`o-${i}`}
                  style={{
                    display: 'flex',
                    justifyContent: 'space-between',
                    alignItems: 'center',
                    gap: 8,
                    fontSize: 12,
                    padding: '6px 8px',
                    background: 'var(--bg)',
                    border: '1px solid var(--rule)',
                  }}
                >
                  <div style={{ display: 'flex', alignItems: 'center', gap: 6, minWidth: 0 }}>
                    <span className="pill pill-warn">다른 회사 추정</span>
                    <span className="pill">{s.kind}</span>
                    <span style={{ overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap' }} title={s.title}>
                      {s.title}
                    </span>
                  </div>
                  {s.url && (
                    <a href={s.url} target="_blank" rel="noreferrer" style={{ flexShrink: 0 }}>
                      열기 ↗
                    </a>
                  )}
                </div>
              ))}
            </div>
          )}
        </div>
      )}
    </div>
  );
};
