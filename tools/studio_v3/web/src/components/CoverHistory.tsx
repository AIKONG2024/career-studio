import React, { useEffect, useRef, useState } from 'react';
import { Activity } from './motion/Activity';
import { History } from 'lucide-react';
import { historyApi, type HistoryItem } from '../api_history';
import type { OutputItem } from '../types';
import { countByRule, countUnit } from '../utils/charCount';

interface Props {
  outputId: string;
  countRule: string;
  disabled?: boolean;
  /** 지금 쓰던 글을 먼저 저장한다. 못 했으면 false. */
  beforeRestore: () => Promise<boolean>;
  /** 화면이 알고 있는 저장 시각(저장 충돌 규칙). */
  knownVersion: () => string | undefined;
  onRestored: (saved: OutputItem) => Promise<void> | void;
  onNotify: (message: string, isError?: boolean) => void;
}

const when = (stamp: string) => {
  const d = new Date(stamp);
  return Number.isNaN(d.getTime())
    ? '언제인지 모름'
    : d.toLocaleString('ko-KR', { month: 'long', day: 'numeric', hour: 'numeric', minute: '2-digit' });
};

export const CoverHistory: React.FC<Props> = ({
  outputId, countRule, disabled, beforeRestore, knownVersion, onRestored, onNotify,
}) => {
  const [items, setItems] = useState<HistoryItem[] | null>(null);
  const [activity, setActivity] = useState('');
  const pending = useRef<object>();
  useEffect(() => {
    setItems(null);
    setActivity('');
    return () => { pending.current = undefined; };
  }, [outputId]);

  const run = async (label: string, task: (current: () => boolean) => Promise<void>, error: string) => {
    if (pending.current || disabled) return;
    const token = {};
    pending.current = token;
    const current = () => pending.current === token;
    setActivity(label);
    try {
      if (await beforeRestore() && current()) await task(current);
    } catch {
      if (current()) onNotify(error, true);
    } finally {
      if (current()) {
        pending.current = undefined;
        setActivity('');
      }
    }
  };

  const open = async () => {
    if (items) return setItems(null);
    await run('지난 글 불러오는 중', async (current) => {
      const loaded = await historyApi.list(outputId);
      if (current()) setItems(loaded.items);
    }, '지난 글을 불러오지 못했어요.');
  };

  const restore = (hid: string) => run('지난 글 되살리는 중', async (current) => {
    const saved = await historyApi.restore(outputId, hid, knownVersion());
    if (!current()) return;
    await onRestored(saved);
    if (!current()) return;
    setItems(null);
    onNotify('지난 글로 되살렸어요. 바꾸기 전 글도 지난 글에 남아 있어요.');
  }, '되살리지 못했어요. 다른 창에서 글이 바뀌었을 수 있어요. 화면을 새로 고친 뒤 다시 해 주세요.');

  return (
    <div style={{ marginTop: 6 }}>
      <button type="button" className="btn sm" aria-expanded={Boolean(items)} aria-busy={activity === '지난 글 불러오는 중'} disabled={disabled || !!activity} onClick={() => void open()}>
        <History size={14} aria-hidden="true" /> 지난 글
      </button>
      {activity && <Activity label={activity} />}
      {items && (
        <div style={{ border: '1px solid var(--rule)', marginTop: 6, padding: 10, maxHeight: 320, overflowY: 'auto' }}>
          {items.length === 0 ? (
            <p style={{ margin: 0, fontSize: 'max(12px, 0.86rem)' }}>아직 남은 지난 글이 없어요. 글을 크게 고치면 앞 글이 여기에 남아요.</p>
          ) : (
            <ul style={{ listStyle: 'none', margin: 0, padding: 0, display: 'grid', gap: 10 }}>
              {items.map((h) => (
                <li key={h.id} style={{ borderBottom: '1px solid var(--rule)', paddingBottom: 8 }}>
                  <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', gap: 8, flexWrap: 'wrap' }}>
                    <span style={{ fontSize: 'max(12px, 0.82rem)', color: 'var(--mute)' }}>
                      {when(h.saved_at)} · {countByRule(h.text, countRule)}{countUnit(countRule)}
                    </span>
                    <button type="button" className="btn sm" disabled={!!activity || disabled} onClick={() => void restore(h.id)}>
                      이 글로 되살리기
                    </button>
                  </div>
                  <details style={{ fontSize: 'max(12px, 0.9rem)' }}>
                    <summary style={{ cursor: 'pointer', minHeight: 24 }}>{h.text.slice(0, 60)}{h.text.length > 60 ? '…' : ''}</summary>
                    <div style={{ whiteSpace: 'pre-wrap', lineHeight: 1.75 }}>{h.text}</div>
                  </details>
                </li>
              ))}
            </ul>
          )}
        </div>
      )}
    </div>
  );
};
