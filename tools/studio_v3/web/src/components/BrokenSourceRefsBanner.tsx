import { Activity } from './motion/Activity';
import React, { useEffect, useMemo, useState } from 'react';
import { AlertTriangle, RefreshCw, RotateCcw, Trash2 } from 'lucide-react';
import { safetyApi, type TrashItem } from '../api_safety';
import type { SourceItem } from '../types';
import './BrokenSourceRefsBanner.css';

interface Props {
  rawCitedIds: string[] | undefined;
  sources: SourceItem[];
  onChangeCitedIds: (nextIds: string[]) => Promise<void> | void;
  onReload: () => Promise<void> | void;
  onNotify: (msg: string, isErr?: boolean) => void;
}

export const BrokenSourceRefsBanner: React.FC<Props> = ({
  rawCitedIds,
  sources,
  onChangeCitedIds,
  onReload,
  onNotify,
}) => {
  const [trashMap, setTrashMap] = useState<Record<string, TrashItem>>({});
  const [pickedReplace, setPickedReplace] = useState<Record<string, string>>({});
  const [busyId, setBusyId] = useState<string | null>(null);

  const liveIdSet = useMemo(() => new Set(sources.map((s) => s.id)), [sources]);
  const rawList = useMemo(
    () => (Array.isArray(rawCitedIds) ? Array.from(new Set(rawCitedIds.filter((x) => typeof x === 'string' && x))) : []),
    [rawCitedIds]
  );
  const missingIds = useMemo(() => rawList.filter((id) => !liveIdSet.has(id)), [rawList, liveIdSet]);
  const replacementCandidates = useMemo(
    () => sources.filter((s) => (s.kind === 'experience' || s.kind === 'perspective') && !rawList.includes(s.id)),
    [sources, rawList]
  );

  useEffect(() => {
    if (missingIds.length === 0) return;
    let alive = true;
    safetyApi
      .listTrash()
      .then((res) => {
        if (!alive) return;
        const m: Record<string, TrashItem> = {};
        for (const it of res.items || []) {
          if (it.kind === 'source' && it.original_id && !m[it.original_id]) {
            m[it.original_id] = it;
          }
        }
        setTrashMap(m);
      })
      .catch(() => {});
    return () => {
      alive = false;
    };
  }, [missingIds.join('|')]);

  if (missingIds.length === 0) return null;

  const handleRemove = async (brokenId: string) => {
    setBusyId(brokenId);
    try {
      const next = rawList.filter((id) => id !== brokenId);
      await onChangeCitedIds(next);
      onNotify('지운 경험 연결을 이 문항에서 뺐어요.');
    } catch (e: any) {
      onNotify(e?.message || '지운 경험 연결을 빼지 못했어요.', true);
    } finally {
      setBusyId(null);
    }
  };

  const handleReplace = async (brokenId: string) => {
    const repId = pickedReplace[brokenId];
    if (!repId) {
      onNotify('바꿀 다른 경험을 먼저 골라 주세요.', true);
      return;
    }
    setBusyId(brokenId);
    try {
      const rest = rawList.filter((id) => id !== brokenId);
      const next = Array.from(new Set([...rest, repId]));
      await onChangeCitedIds(next);
      onNotify('다른 경험으로 바꿔 연결했어요.');
    } catch (e: any) {
      onNotify(e?.message || '경험을 바꾸지 못했어요.', true);
    } finally {
      setBusyId(null);
    }
  };

  const handleRestore = async (brokenId: string, item: TrashItem) => {
    setBusyId(brokenId);
    try {
      const res = await safetyApi.restoreTrash(item.bundle_id);
      const next = res.reassigned && res.id ? rawList.map((id) => (id === brokenId ? res.id : id)) : rawList;
      await onChangeCitedIds(next);
      window.dispatchEvent(new CustomEvent('jaso:trash-changed'));
      await onReload();
      onNotify(`'${item.title}' 경험을 휴지통에서 되살려 다시 연결했어요.`);
    } catch (e: any) {
      onNotify(e?.message || '휴지통에서 되살리지 못했어요.', true);
    } finally {
      setBusyId(null);
    }
  };

  return (
    <div className="broken-ref-wrap" role="status" aria-live="polite">
      {missingIds.map((bid, idx) => {
        const tr = trashMap[bid];
        const isBusy = busyId === bid;
        const selectId = `broken-ref-select-${idx}`;
        return (
          <div key={bid} className="broken-ref-card">
            <div className="broken-ref-head">
              <span className="broken-ref-title">
                <AlertTriangle size={13} aria-hidden="true" /> 지운 경험이에요
                {tr?.title ? ` · ${tr.title}` : ''}
              </span>
            </div>
            <p className="broken-ref-desc">
              이 문항에서 고른 경험이 지워져 있어요. 휴지통에서 되살리거나 다른 경험으로 바꿀 수 있어요.
            </p>
            <div className="broken-ref-actions">
              {isBusy && <Activity label="자료 연결을 변경하는 중" live={false} />}
              {tr && (
                <button
                  type="button"
                  className="broken-ref-btn primary"
                  disabled={isBusy}
                  onClick={() => void handleRestore(bid, tr)}
                >
                  <RotateCcw size={12} aria-hidden="true" /> 휴지통에서 되살리기
                </button>
              )}
              <button
                type="button"
                className="broken-ref-btn"
                disabled={isBusy}
                onClick={() => void handleRemove(bid)}
              >
                <Trash2 size={12} aria-hidden="true" /> 이 문항에서 빼기
              </button>
            </div>
            {replacementCandidates.length > 0 && (
              <div className="broken-ref-actions">
                <label htmlFor={selectId} className="broken-ref-select-label">
                  다른 경험으로 바꾸기
                </label>
                <select
                  id={selectId}
                  className="broken-ref-select"
                  value={pickedReplace[bid] || ''}
                  onChange={(e) => setPickedReplace((prev) => ({ ...prev, [bid]: e.target.value }))}
                  disabled={isBusy}
                >
                  <option value="">경험을 골라 주세요</option>
                  {replacementCandidates.map((s) => (
                    <option key={s.id} value={s.id}>
                      {s.title}
                    </option>
                  ))}
                </select>
                <button
                  type="button"
                  className="broken-ref-btn"
                  disabled={isBusy || !pickedReplace[bid]}
                  onClick={() => void handleReplace(bid)}
                >
                  <RefreshCw size={12} aria-hidden="true" /> 바꾸기
                </button>
              </div>
            )}
          </div>
        );
      })}
    </div>
  );
};
