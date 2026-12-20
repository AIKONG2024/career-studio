import React, { useState } from 'react';
import { AlertTriangle, ChevronDown, ChevronRight, Globe, Plus, Trash2 } from 'lucide-react';
import { deleteUserIntelSource } from '../api_target_extra';
import type { CollectedBundle } from '../types';
import { UserIntelAdder } from './UserIntelAdder';
import { CompanyVerifyBanner } from './CompanyVerifyBanner';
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
}

interface Props {
  collected: CollectedBundle | null | undefined;
  open: boolean;
  onToggle: () => void;
  targetId?: string;
  disabled?: boolean;
  showAdder?: boolean;
  onToggleAdder?: () => void;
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

      <CompanyVerifyBanner
        verify={(collected as any)?.company_verify}
        sourcesOpen={open}
        onOpenSources={onToggle}
        onOpenAdder={targetId && onToggleAdder && !showAdder ? onToggleAdder : undefined}
        disabled={disabled}
      />

      {showAdder && targetId && onReload && onNotify && (
        <div style={{ padding: '12px 16px', borderTop: '1px solid var(--rule)' }}>
          <UserIntelAdder
            targetId={targetId}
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
              아직 모아 둔 기업 자료가 없어요. 위쪽 ‘내가 찾은 자료 더하기’로 직접 찾은 글이나 파일을 넣어 둘 수 있어요.
            </div>
          ) : (
            <div style={{ display: 'flex', flexDirection: 'column', gap: 6 }}>
              {matched.map((s, i) => {
                const isUser = Boolean(s.user_added || s.kind === '내가 넣은 자료');
                return (
                  <div
                    key={s.id || `m-${i}`}
                    style={{
                      display: 'flex',
                      justifyContent: 'space-between',
                      alignItems: 'center',
                      gap: 8,
                      fontSize: 12,
                      padding: '8px 10px',
                      background: isUser ? 'var(--ok-soft)' : 'var(--soft-bg)',
                      border: isUser ? '1px solid var(--ok)' : '1px solid var(--rule)',
                    }}
                  >
                    <div style={{ display: 'flex', alignItems: 'center', gap: 6, minWidth: 0, flexWrap: 'wrap' }}>
                      <span className={isUser ? 'pill pill-ok' : 'pill'}>
                        {isUser ? '내가 넣은 자료' : s.kind}
                      </span>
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
                    </div>
                    <div style={{ display: 'inline-flex', alignItems: 'center', gap: 6, flexShrink: 0 }}>
                      {s.url && (
                        <a href={s.url} target="_blank" rel="noreferrer" style={{ fontSize: 12 }}>
                          열기 ↗
                        </a>
                      )}
                      {isUser && s.id && targetId && (
                        <button
                          type="button"
                          className="fix4b-btn"
                          disabled={disabled || deletingId === s.id}
                          aria-label={`내가 넣은 자료 ${s.title} 삭제`}
                          onClick={() => void handleDeleteUserSource(s)}
                        >
                          <Trash2 size={12} aria-hidden="true" /> 삭제
                        </button>
                      )}
                    </div>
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
