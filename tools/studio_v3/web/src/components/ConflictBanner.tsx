import React, { useEffect, useRef, useState } from 'react';
import { AlertTriangle, Check, Copy, Download, Upload } from 'lucide-react';
import { copyToClipboard } from '../utils/text';

export interface ConflictBannerProps {
  /** 다른 창에 저장된 서버 최신 글 미리보기(없으면 접기 생략) */
  serverPreview?: string;
  /** 다른 창이 저장한 시각(ISO 문자열) */
  serverUpdatedAt?: string;
  /** '내 글 복사'를 눌렀을 때 복사할 현재 화면의 내 글 */
  getMyTextToCopy: () => string;
  /** '그 글 불러오기' 클릭 시 서버 최신 기록으로 교체 */
  onLoadServer: () => void | Promise<void>;
  /** '내 글로 덮어쓰기' 클릭 시 최신 updated_at 기준으로 내 글 강제 저장 */
  onOverwriteMine: () => void | Promise<void>;
  busy?: boolean;
}

function formatShortTime(iso?: string): string {
  if (!iso) return '';
  try {
    const d = new Date(iso);
    if (Number.isNaN(d.getTime())) return '';
    return d.toLocaleTimeString('ko-KR', { hour: '2-digit', minute: '2-digit', second: '2-digit' });
  } catch {
    return '';
  }
}

export const ConflictBanner: React.FC<ConflictBannerProps> = ({
  serverPreview,
  serverUpdatedAt,
  getMyTextToCopy,
  onLoadServer,
  onOverwriteMine,
  busy = false,
}) => {
  const [copied, setCopied] = useState(false);
  const [showPreview, setShowPreview] = useState(false);
  const bannerRef = useRef<HTMLDivElement>(null);
  const timeStr = formatShortTime(serverUpdatedAt);

  useEffect(() => {
    bannerRef.current?.scrollIntoView({ behavior: 'smooth', block: 'nearest' });
  }, []);

  const handleCopy = async () => {
    const txt = getMyTextToCopy();
    const ok = await copyToClipboard(txt || '');
    if (ok) {
      setCopied(true);
      window.setTimeout(() => setCopied(false), 2500);
    }
  };

  return (
    <div
      ref={bannerRef}
      role="alert"
      data-testid="conflict-banner"
      style={{
        border: '1.5px solid var(--bad)',
        background: 'var(--bad-soft)',
        borderRadius: 10,
        padding: '12px 14px',
        margin: '8px 0 12px',
        display: 'flex',
        flexDirection: 'column',
        gap: 8,
      }}
    >
      <div style={{ display: 'flex', alignItems: 'flex-start', gap: 8 }}>
        <AlertTriangle size={17} style={{ color: 'var(--bad)', flexShrink: 0, marginTop: 2 }} aria-hidden="true" />
        <div style={{ flex: 1, minWidth: 0 }}>
          <div style={{ fontWeight: 700, fontSize: 14, color: 'var(--bad)' }}>
            다른 창에서 더 나중에 저장한 글이 있어요{timeStr ? ` (${timeStr})` : ''}
          </div>
          <div style={{ fontSize: 13, color: 'var(--ink)', marginTop: 3, lineHeight: 1.5 }}>
            지금 화면의 저장을 잠시 멈춰 두었어요. 고르기 전에는 어느 쪽 글도 덮지 않아요.
            다른 창의 글을 불러오면 지금 화면의 글은 바뀌므로, 필요하면 먼저 <strong>내 글 복사</strong>를 눌러 두세요.
          </div>
        </div>
      </div>

      {serverPreview && serverPreview.trim().length > 0 && (
        <div>
          <button
            type="button"
            className="btn ghost sm"
            onClick={() => setShowPreview((v) => !v)}
            style={{ fontSize: 12, padding: '2px 6px' }}
          >
            {showPreview ? '다른 창에 저장된 글 접기' : '다른 창에 저장된 글 미리 보기'}
          </button>
          {showPreview && (
            <div
              style={{
                marginTop: 6,
                padding: '8px 10px',
                borderRadius: 6,
                border: '1px solid var(--line)',
                background: 'var(--bg)',
                fontSize: 12.5,
                lineHeight: 1.55,
                whiteSpace: 'pre-wrap',
                maxHeight: 180,
                overflowY: 'auto',
                color: 'var(--ink)',
              }}
            >
              {serverPreview}
            </div>
          )}
        </div>
      )}

      <div style={{ display: 'flex', gap: 8, flexWrap: 'wrap', alignItems: 'center' }}>
        <button type="button" className="btn sm" disabled={busy} onClick={() => void handleCopy()}>
          {copied ? <Check size={12} /> : <Copy size={12} />}
          {copied ? '내 글 복사됨' : '내 글 복사'}
        </button>
        <button type="button" className="btn sm solid" disabled={busy} onClick={() => void onLoadServer()}>
          <Download size={12} /> 그 글 불러오기
        </button>
        <button
          type="button"
          className="btn sm"
          disabled={busy}
          onClick={() => void onOverwriteMine()}
          style={{ borderColor: 'var(--bad)', color: 'var(--bad)' }}
        >
          <Upload size={12} /> 내 글로 덮어쓰기
        </button>
      </div>
    </div>
  );
};
