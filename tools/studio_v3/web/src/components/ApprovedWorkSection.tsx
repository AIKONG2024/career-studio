import React, { useCallback, useEffect, useState } from 'react';
import { RefreshCw, ShieldCheck, Trash2 } from 'lucide-react';
import { api, req } from '../api';
import type { OutboundApprovedEntry, OutboundScope } from '../types_outbound';
import './ApprovedWorkSection.css';

interface Props {
  open: boolean;
  onNotify: (msg: string, isErr?: boolean) => void;
}

const SCOPE_LABELS: Record<OutboundScope, string> = {
  target: '지원할 곳',
  source: '경험',
  new_target: '새 지원할 곳',
};

const AGENT_LABELS: Record<string, string> = {
  claude: 'Claude Code',
  codex: 'Codex',
  gemini: 'Gemini (Antigravity)',
};

function formatApprovedTime(iso: string): string {
  if (!iso) return '';
  try {
    const d = new Date(iso);
    if (Number.isNaN(d.getTime())) return '';
    return d.toLocaleTimeString('ko-KR', { hour: '2-digit', minute: '2-digit', hour12: false });
  } catch {
    return '';
  }
}

export const ApprovedWorkSection: React.FC<Props> = ({ open, onNotify }) => {
  const [items, setItems] = useState<OutboundApprovedEntry[]>([]);
  const [loading, setLoading] = useState(false);
  const [err, setErr] = useState<string | null>(null);
  const [busyKey, setBusyKey] = useState<string | null>(null);

  const load = useCallback(async () => {
    setLoading(true);
    setErr(null);
    try {
      const res = await api.getOutboundStatus();
      setItems(Array.isArray(res?.approved) ? res.approved : []);
    } catch (e: any) {
      setErr(e?.message || '승인한 작업 목록을 불러오지 못했어요.');
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    if (open) {
      void load();
    }
  }, [open, load]);

  const revokeOne = async (item: OutboundApprovedEntry) => {
    const key = `${item.scope}:${item.scope_id}`;
    if (busyKey) return;
    setBusyKey(key);
    try {
      await req('POST', '/outbound/revoke', { scope: item.scope, scope_id: item.scope_id });
      setItems((prev) => prev.filter((x) => !(x.scope === item.scope && x.scope_id === item.scope_id)));
      onNotify(`'${item.title || SCOPE_LABELS[item.scope]}' 승인을 취소했어요. 다음에 보낼 때 다시 물어요.`);
    } catch (e: any) {
      onNotify(e?.message || '승인을 취소하지 못했어요.', true);
    } finally {
      setBusyKey(null);
    }
  };

  const revokeAll = async () => {
    if (busyKey || items.length === 0) return;
    if (!window.confirm(`승인해 둔 작업 ${items.length}건을 모두 취소할까요? 다음에 보낼 때 다시 승인 창이 떠요.`)) {
      return;
    }
    setBusyKey('__all__');
    try {
      await req('POST', '/outbound/revoke', { all: true });
      setItems([]);
      onNotify('승인한 작업을 모두 취소했어요.');
    } catch (e: any) {
      onNotify(e?.message || '승인을 모두 취소하지 못했어요.', true);
    } finally {
      setBusyKey(null);
    }
  };

  return (
    <section className="approved-work-sec" aria-label="승인한 작업">
      <div className="approved-work-head">
        <div className="approved-work-title">
          <ShieldCheck size={14} style={{ color: 'var(--accent)' }} aria-hidden="true" />
          <span>승인한 작업 ({items.length})</span>
        </div>
        <div className="approved-work-head-actions">
          <button
            type="button"
            className="approved-work-btn"
            disabled={loading || Boolean(busyKey)}
            onClick={() => void load()}
          >
            <RefreshCw size={12} aria-hidden="true" />
            <span>새로고침</span>
          </button>
          {items.length >= 2 && (
            <button
              type="button"
              className="approved-work-btn is-danger"
              disabled={Boolean(busyKey)}
              onClick={() => void revokeAll()}
            >
              <Trash2 size={12} aria-hidden="true" />
              <span>{busyKey === '__all__' ? '취소하는 중…' : '모두 취소'}</span>
            </button>
          )}
        </div>
      </div>

      <p className="approved-work-hint">
        승인 기록은 프로그램을 켜 둔 동안에만 메모리에 남아요. 여기서 취소하면 다음에 AI나 자료 모으기를 누를 때 다시 확인 창이 떠요.
      </p>

      {loading ? (
        <div className="approved-work-empty">승인한 작업 목록을 불러오는 중이에요…</div>
      ) : err ? (
        <div className="approved-work-err" role="alert">
          <span>{err}</span>
          <button type="button" className="approved-work-btn" onClick={() => void load()}>
            다시 불러오기
          </button>
        </div>
      ) : items.length === 0 ? (
        <div className="approved-work-empty">
          지금 승인해 둔 작업이 없어요. AI나 기업 자료 모으기를 처음 누를 때 승인 창이 떠요.
        </div>
      ) : (
        <ul className="approved-work-list">
          {items.map((item) => {
            const key = `${item.scope}:${item.scope_id}`;
            const timeTxt = formatApprovedTime(item.approved_at);
            const agentTxt = AGENT_LABELS[item.agent_id] || item.agent_id || 'AI';
            return (
              <li key={key} className="approved-work-item">
                <div className="approved-work-info">
                  <div className="approved-work-item-top">
                    <span className="approved-work-kind">{SCOPE_LABELS[item.scope] || '작업'}</span>
                    <span className="approved-work-name">{item.title || '이름 없는 작업'}</span>
                  </div>
                  <span className="approved-work-meta">
                    {agentTxt}
                    {timeTxt ? ` · ${timeTxt} 승인` : ''}
                  </span>
                </div>
                <button
                  type="button"
                  className="approved-work-btn is-danger"
                  disabled={Boolean(busyKey)}
                  onClick={() => void revokeOne(item)}
                >
                  {busyKey === key ? '취소 중…' : '승인 취소'}
                </button>
              </li>
            );
          })}
        </ul>
      )}
    </section>
  );
};
