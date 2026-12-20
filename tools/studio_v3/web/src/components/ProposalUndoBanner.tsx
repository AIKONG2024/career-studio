import React, { useEffect, useRef, useState } from 'react';
import { RotateCcw } from 'lucide-react';
import { safetyApi, type ProposalUndoInfo, type ProposalUndoResult } from '../api_safety';
import './ProposalUndoBanner.css';

interface Props {
  scopeKey: string;
  watchKey: string;
  localDraftKey?: string;
  onUndone: (res: ProposalUndoResult) => Promise<void> | void;
  onNotify: (msg: string, isErr?: boolean) => void;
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

  // 사용자가 받은 뒤 직접 고치기 시작하면 저장 전이라도 즉시 숨긴다
  useEffect(() => {
    if (!undo || !capturedLocalRef.current) return;
    if (
      capturedLocalRef.current.undoId === undo.undo_id &&
      localDraftKey !== capturedLocalRef.current.localKey
    ) {
      setUndo(null);
      capturedLocalRef.current = null;
    }
  }, [localDraftKey, undo]);

  if (!undo) return null;

  const handleUndo = async () => {
    if (busy) return;
    setBusy(true);
    try {
      const res = await safetyApi.undoProposal(scopeKey, undo.undo_id);
      setUndo(null);
      capturedLocalRef.current = null;
      await onUndone(res);
      onNotify(`방금 받은 ${res.label || 'AI 초안'}${eulReul(res.label || 'AI 초안')} 이전 내용으로 되돌렸어요.`);
    } catch (e: any) {
      setUndo(null);
      capturedLocalRef.current = null;
      onNotify(e?.message || '되돌리지 못했어요.', true);
    } finally {
      setBusy(false);
    }
  };

  return (
    <div className="prop-undo-banner" role="status" aria-live="polite" style={style}>
      <span className="prop-undo-msg">
        방금 받은 <strong>{undo.label}</strong>{eulReul(undo.label)} 이전 내용으로 한 번 되돌릴 수 있어요.
      </span>
      <button
        type="button"
        className="prop-undo-btn"
        disabled={busy}
        onClick={() => void handleUndo()}
      >
        <RotateCcw size={13} aria-hidden="true" />
        {busy ? '되돌리는 중…' : '방금 받은 것 되돌리기'}
      </button>
    </div>
  );
};
