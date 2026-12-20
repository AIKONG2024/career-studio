import React, { useEffect, useId, useRef, useState } from 'react';
import { ChevronDown, ChevronRight } from 'lucide-react';
import { getRequestMaterials, type StreamPayload } from '../api';
import type { RequestMaterial, RequestMaterialPreview } from '../types_outbound';
import './RequestMaterialsPreview.css';

export function RequestMaterialList({ items, onToggle, disabled }: {
  items: RequestMaterial[];
  onToggle?: (id: string) => void;
  disabled?: boolean;
}) {
  return <ul className="request-material-list">
    {items.map(item => <li key={item.id} className="request-material-row">
      <span className="request-material-label">{item.label}</span>
      <span className="request-material-chars">{item.chars.toLocaleString()}자{item.excluded ? ' · 제외됨' : ''}</span>
      {onToggle && item.can_exclude && <button className="btn request-material-toggle" type="button"
        disabled={disabled} aria-label={`${item.label} ${item.excluded ? '다시 넣기' : '이번엔 빼기'}`}
        onClick={() => onToggle(item.id)}>{item.excluded ? '다시 넣기' : '이번엔 빼기'}</button>}
      {onToggle && !item.can_exclude && <span className="request-material-required">함께 포함</span>}
    </li>)}
  </ul>;
}

export function useShortcutReview(scopeKey: string) {
  const [pending, setPending] = useState<StreamPayload | null>(null);
  const resolver = useRef<((ids: string[] | null) => void) | null>(null);
  const settle = (ids: string[] | null) => {
    const resolve = resolver.current;
    resolver.current = null;
    setPending(null);
    resolve?.(ids);
  };
  useEffect(() => {
    setPending(null);
    return () => {
      resolver.current?.(null);
      resolver.current = null;
    };
  }, [scopeKey]);
  return {
    pending,
    confirm: (payload: StreamPayload) => new Promise<string[] | null>(resolve => {
      resolver.current?.(null);
      resolver.current = resolve;
      setPending(payload);
    }),
    settle,
  };
}

export function RequestMaterialsPreview({ payload, revision, disabled, onExclude, shortcut, onShortcut }: {
  payload: StreamPayload;
  revision: string;
  disabled: boolean;
  onExclude: (ids: string[]) => void;
  shortcut?: boolean;
  onShortcut?: (ids: string[] | null) => void;
}) {
  const [expanded, setExpanded] = useState(false);
  const [preview, setPreview] = useState<RequestMaterialPreview | null>(null);
  const [loadedKey, setLoadedKey] = useState('');
  const [error, setError] = useState(false);
  const panelId = useId();
  const serialized = JSON.stringify(payload);
  const previewKey = `${serialized}:${revision}`;
  const fresh = loadedKey === previewKey && preview !== null;
  useEffect(() => { if (shortcut) setExpanded(true); }, [shortcut]);
  useEffect(() => {
    if (disabled) return;
    let active = true;
    setError(false);
    const timeout = window.setTimeout(() => {
      getRequestMaterials(JSON.parse(serialized)).then(result => {
        if (active) { setPreview(result); setLoadedKey(previewKey); }
      }).catch(() => { if (active) { setPreview(null); setError(true); } });
    }, 350);
    return () => { active = false; window.clearTimeout(timeout); };
  }, [serialized, previewKey, disabled]);
  const current = preview?.request_items.filter(item => !item.excluded).length;
  const excluded = payload.exclude_items || [];
  return <div className="request-material-review">
    <button className="request-material-summary" type="button" aria-expanded={expanded} aria-controls={panelId}
      onClick={() => setExpanded(value => !value)}>
      {expanded ? <ChevronDown size={14} aria-hidden="true" /> : <ChevronRight size={14} aria-hidden="true" />}
      이번에 보내는 것{preview && fresh ? ` · ${current}개 · 약 ${preview.request_total_chars.toLocaleString()}자` : error ? ' · 확인하지 못했어요' : ' · 확인 중이에요'}
    </button>
    {expanded && <>
      <div id={panelId} className="request-material-panel">
        {shortcut && <p className="request-material-shortcut">이번 부탁 · {payload.message}</p>}
        <p>이번 요청에서만 빼고, 다음 요청에는 다시 넣어요. 같은 내용이 본문이나 내 말에 있다면 함께 갈 수 있어요. 응답에 따라 초안을 다듬을 때 일부를 다시 보내기도 해요.</p>
        {preview && <RequestMaterialList items={preview.request_items} disabled={disabled || !fresh}
          onToggle={id => onExclude(excluded.includes(id) ? excluded.filter(x => x !== id) : [...excluded, id])} />}
      </div>
      {shortcut && <div className="request-material-actions">
        <button type="button" className="btn" onClick={() => onShortcut?.(null)}>취소</button>
        <button type="button" className="btn accent" disabled={!fresh || disabled}
          onClick={() => onShortcut?.(excluded)}>지금 보내기</button>
      </div>}
    </>}
  </div>;
}
