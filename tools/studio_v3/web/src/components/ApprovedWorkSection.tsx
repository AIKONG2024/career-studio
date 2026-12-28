import { Activity } from './motion/Activity';
import React, { useCallback, useEffect, useRef, useState } from 'react';
import { RefreshCw, ShieldCheck, Trash2 } from 'lucide-react';
import { api, req } from '../api';
import type { OutboundApprovedEntry, OutboundScope } from '../types_outbound';
import './ApprovedWorkSection.css';

interface Props {
  open: boolean;
  onNotify: (msg: string, isErr?: boolean) => void;
}

const SCOPE_LABELS: Record<OutboundScope, string> = {
  posting_read: '공고 읽기',
  target: '지원할 곳',
  source: '경험',
  new_target: '새 지원할 곳',
  style_recommend: '합격 스타일 추천',
};

const AGENT_LABELS: Record<string, string> = {
  browser: '공고 브라우저',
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
  const inFlight = useRef(false);
  const [loading, setLoading] = useState(false);
  const [err, setErr] = useState<string | null>(null);
  const [busyKey, setBusyKey] = useState<string | null>(null);

  const load = useCallback(async () => {
    if (inFlight.current) return;
    inFlight.current = true;
    setLoading(true);
    setErr(null);
    try {
      const res = await api.getOutboundStatus();
      setItems(Array.isArray(res?.approved) ? res.approved : []);
    } catch (e: any) {
      setErr(e?.message || '승인한 작업 목록을 불러오지 못했어요.');
    } finally {
      inFlight.current = false;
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
    if (inFlight.current) return;
    inFlight.current = true;
    setBusyKey(key);
    try {
      await req('POST', '/outbound/revoke', { scope: item.scope, scope_id: item.scope_id });
      setItems((prev) => prev.filter((x) => !(x.scope === item.scope && x.scope_id === item.scope_id)));
      onNotify(`'${item.title || SCOPE_LABELS[item.scope]}' 승인을 취소했어요. 다음에 보낼 때 다시 물어요.`);
    } catch (e: any) {
      onNotify(e?.message || '승인을 취소하지 못했어요.', true);
    } finally {
      inFlight.current = false;
      setBusyKey(null);
    }
  };

  const revokeAll = async () => {
    if (inFlight.current || items.length === 0) return;
    if (!window.confirm(`승인해 둔 작업 ${items.length}건을 모두 취소할까요? 다음에 보낼 때 다시 승인 창이 떠요.`)) {
      return;
    }
    inFlight.current = true;
    setBusyKey('__all__');
    try {
      await req('POST', '/outbound/revoke', { all: true });
      setItems([]);
      onNotify('승인한 작업을 모두 취소했어요.');
    } catch (e: any) {
      onNotify(e?.message || '승인을 모두 취소하지 못했어요.', true);
    } finally {
      inFlight.current = false;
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
            aria-busy={loading}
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
              aria-busy={busyKey === '__all__'}
              onClick={() => void revokeAll()}
            >
              {busyKey === '__all__' ? <Activity variant="button" label="승인 모두 취소 중"/>
                : <><Trash2 size={12} aria-hidden="true" /><span>모두 취소</span></>}
            </button>
          )}
        </div>
      </div>

      <p className="approved-work-hint">
        승인 기록은 프로그램을 켜 둔 동안에만 메모리에 남아요. 여기서 취소하면 다음에 AI나 자료 모으기를 누를 때 다시 확인 창이 떠요.
      </p>

      {loading ? (
        <div className="approved-work-empty"><Activity label="승인한 작업 불러오는 중"/></div>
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
                    {[agentTxt, item.model_label, item.effort_label].filter(Boolean).join(' · ')}
                    {timeTxt ? ` · ${timeTxt} 승인` : ''}
                  </span>
                </div>
                <button
                  type="button"
                  className="approved-work-btn is-danger"
                  disabled={Boolean(busyKey)}
                  aria-busy={busyKey === key}
                  onClick={() => void revokeOne(item)}
                >
                  {busyKey === key ? <Activity variant="button" label="승인 취소 중"/> : '승인 취소'}
                </button>
              </li>
            );
          })}
        </ul>
      )}
    </section>
  );
};
