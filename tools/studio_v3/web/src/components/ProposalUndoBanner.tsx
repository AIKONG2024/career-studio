import { Activity } from './motion/Activity';
import React, { useEffect, useRef, useState } from 'react';
import { RotateCcw } from 'lucide-react';
import { safetyApi, type ProposalUndoInfo, type ProposalUndoResult } from '../api_safety';
import { enqueueRecordSave } from '../utils/saveGuard';
import './ProposalUndoBanner.css';

interface Props {
  scopeKey: string;
  watchKey: string;
  localDraftKey?: string;
  onUndone: (res: ProposalUndoResult) => Promise<void> | void;
  onNotify: (msg: string, isErr?: boolean) => void;
  /** 같은 기록의 저장과 차례를 맞춰요. 되돌리는 동안 친 글이 겹친 것으로 보이지 않게 */
  queueKey?: string;
  onSaved?: (record: any) => void;
  style?: React.CSSProperties;
}

function eulReul(word: string): string {
  const s = (word || '').trim();
  if (!s) return '을';
  const code = s.charCodeAt(s.length - 1);
  if (code >= 0xac00 && code <= 0xd7a3) {
    return (code - 0xac00) % 28 !== 0 ? '을' : '를';
  }
  return '을';
}

export const ProposalUndoBanner: React.FC<Props> = ({
  scopeKey,
  watchKey,
  localDraftKey,
  onUndone,
  onNotify,
  queueKey,
  onSaved,
  style,
}) => {
  const [undo, setUndo] = useState<ProposalUndoInfo | null>(null);
  const [busy, setBusy] = useState(false);
  const capturedLocalRef = useRef<{ undoId: string; localKey: string | undefined } | null>(null);
  const latestLocalKeyRef = useRef<string | undefined>(localDraftKey);
  latestLocalKeyRef.current = localDraftKey;

  useEffect(() => {
    if (!scopeKey) {
      setUndo(null);
      capturedLocalRef.current = null;
      return;
    }
    let alive = true;
    safetyApi
      .getProposalUndo(scopeKey)
      .then((res) => {
        if (!alive) return;
        if (res.available && res.undo) {
          setUndo(res.undo);
          capturedLocalRef.current = {
            undoId: res.undo.undo_id,
            localKey: latestLocalKeyRef.current,
          };
        } else {
          setUndo(null);
          capturedLocalRef.current = null;
        }
      })
      .catch(() => {
        if (alive) setUndo(null);
      });
    return () => {
      alive = false;
    };
  }, [scopeKey, watchKey]);

  const newCard = undo?.kind === 'v3-new-source';

  // 사용자가 받은 뒤 직접 고치기 시작하면 저장 전이라도 즉시 숨긴다
  useEffect(() => {
    if (!undo || !capturedLocalRef.current || newCard) return; // 새로 만든 카드의 되돌리기는 열어 둔 카드의 글과 상관없다
    if (
      capturedLocalRef.current.undoId === undo.undo_id &&
      localDraftKey !== capturedLocalRef.current.localKey
    ) {
      setUndo(null);
      capturedLocalRef.current = null;
    }
  }, [localDraftKey, undo]);

  const undoLock = useRef(false);
  if (!undo) return null;

  const handleUndo = async () => {
    if (undoLock.current) return;
    undoLock.current = true;
    setBusy(true);
    try {
      const send = async () => {
        const r = await safetyApi.undoProposal(scopeKey, undo.undo_id);
        if (r.result?.updated_at) onSaved?.(r.result);
        return r;
      };
      const res = await (queueKey ? enqueueRecordSave(queueKey, send) : send());
      await onUndone(res);
      setUndo(null);
      capturedLocalRef.current = null;
      onNotify(
        newCard
          ? `방금 만든 ‘${undo.label}’ 카드를 휴지통으로 보냈어요. 그 초안을 다시 정할 수 있어요.`
          : `방금 받은 ${res.label || 'AI 초안'}${eulReul(res.label || 'AI 초안')} 이전 내용으로 되돌렸어요.`
      );
    } catch (e: any) {
      setUndo(null);
      capturedLocalRef.current = null;
      onNotify(e?.message || '되돌리지 못했어요.', true);
    } finally {
      undoLock.current = false;
      setBusy(false);
    }
  };

  return (
    <div className="prop-undo-banner" role="status" aria-live="polite" style={style}>
      <span className="prop-undo-msg">
        {newCard ? (
          <>방금 만든 <strong>‘{undo.label}’</strong> 카드를 휴지통으로 보내고, 그 초안을 다시 정할 수 있어요.</>
        ) : (
          <>방금 받은 <strong>{undo.label}</strong>{eulReul(undo.label)} 이전 내용으로 한 번 되돌릴 수 있어요.</>
        )}
      </span>
      <button
        type="button"
        className="prop-undo-btn"
        disabled={busy} aria-busy={busy}
        onClick={() => void handleUndo()}
      >
        {busy ? <Activity variant="button" label="되돌리는 중" /> : <><RotateCcw size={13} aria-hidden="true" /> 방금 받은 것 되돌리기</>}
      </button>
    </div>
  );
};
