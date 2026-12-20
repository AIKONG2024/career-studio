import React from 'react';
import { Paperclip } from 'lucide-react';
import type { SourceItem } from '../types';

interface Props {
  source: SourceItem;
  onOpen: (id: string) => void;
}

export const SourceCardItem: React.FC<Props> = React.memo(({ source: s, onOpen }) => {
  const b = s.blocks;
  const preview =
    b.summary || b.stance || b.role || b.detail || b.caption || b.context || b.raw_text || '눌러서 내용 채우기 →';
  const verifiedNums = (s.numbers || [])
    .filter((n) => n.checked === '확인됨' && n.public !== '쓰지 않음' && (n.value || '').trim())
    .map((n) => (n.meaning ? `${n.value} (${n.meaning})` : n.value));
  const metric = b.result_qual || b.result_metric || verifiedNums.slice(0, 2).join(' · ') || '';

  return (
    <button
      type="button"
      data-source-card-id={s.id}
      className={`source-card fix4a-focus-btn ${s.status === 'confirmed' ? 'confirmed' : ''}`}
      onClick={() => onOpen(s.id)}
    >
      <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', gap: 8 }}>
        <span
          style={{
            fontSize: 12,
            color: 'var(--mute)',
            display: 'inline-flex',
            alignItems: 'center',
            flexWrap: 'wrap',
            gap: 4,
          }}
        >
          {s.org ? <span>{s.org}</span> : null}
          {s.org && s.period ? <span aria-hidden="true">·</span> : null}
          {s.period ? <span className="fix3b-period-nowrap">{s.period}</span> : null}
          {!s.org && !s.period ? <span>소속 미입력</span> : null}
        </span>
        <div style={{ display: 'inline-flex', alignItems: 'center', gap: 5 }}>
          {s.attachments.length > 0 && (
            <span className="pill" style={{ fontSize: 12 }} title="증빙 첨부">
              <Paperclip size={11} aria-hidden="true" /> {s.attachments.length}
            </span>
          )}
          <span className={`pill ${s.status === 'confirmed' ? 'pill-ok' : ''}`} style={{ fontSize: 12 }}>
            {s.status === 'confirmed' ? '확정됨' : '정리 중'}
          </span>
        </div>
      </div>

      <div className="display-title" style={{ fontSize: 17, lineHeight: 1.38 }}>
        {s.title}
      </div>
      <div className="clamp-2" style={{ fontSize: 13, color: 'var(--soft)', lineHeight: 1.55 }}>
        {preview}
      </div>

      {metric && (
        <div
          style={{
            fontSize: 12,
            color: 'var(--accent)',
            fontWeight: 700,
            background: 'var(--accent-soft)',
            padding: '5px 8px',
          }}
        >
          <span className="clamp-2">{metric}</span>
        </div>
      )}

      {s.tags.length > 0 && (
        <div style={{ display: 'flex', flexWrap: 'wrap', gap: 4, marginTop: 'auto', paddingTop: 4 }}>
          {s.tags.slice(0, 5).map((tg) => (
            <span key={tg} className="pill" style={{ fontSize: 12 }}>
              #{tg}
            </span>
          ))}
        </div>
      )}
    </button>
  );
});

SourceCardItem.displayName = 'SourceCardItem';
