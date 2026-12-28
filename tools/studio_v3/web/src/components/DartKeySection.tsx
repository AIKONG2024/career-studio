import { Activity } from './motion/Activity';
import React, { useEffect, useRef, useState } from 'react';
import { AlertTriangle, CheckCircle2, KeyRound, Trash2 } from 'lucide-react';
import { api } from '../api';
import { formatSaveError } from '../utils/saveGuard';
import type { V3Settings } from '../types';
import './Fix3bControls.css';

export type SettingsWithDartFlag = V3Settings & { has_dart_api_key?: boolean };
type ClearDartPatch = Partial<V3Settings> & { clear_dart_api_key?: boolean };

interface Props {
  hasSavedKey: boolean;
  value: string;
  editing: boolean;
  onEditingChange: (next: boolean) => void;
  onChange: (next: string) => void;
  onCleared: (nextSettings: SettingsWithDartFlag) => void;
  onNotify: (msg: string, isErr?: boolean) => void;
}

export const DartKeySection: React.FC<Props> = ({
  hasSavedKey,
  value,
  editing,
  onEditingChange,
  onChange,
  onCleared,
  onNotify,
}) => {
  const [confirmClear, setConfirmClear] = useState(false);
  const clearInFlight = useRef(false);
  const [clearing, setClearing] = useState(false);
  const [clearErr, setClearErr] = useState('');
  const inputRef = useRef<HTMLInputElement>(null);

  useEffect(() => {
    if (!hasSavedKey) {
      setConfirmClear(false);
      setClearErr('');
    }
  }, [hasSavedKey]);

  useEffect(() => {
    if (editing && hasSavedKey) {
      window.setTimeout(() => inputRef.current?.focus(), 20);
    }
  }, [editing, hasSavedKey]);

  const handleConfirmClear = async () => {
    if (clearInFlight.current) return;
    clearInFlight.current = true;
    setClearing(true);
    setClearErr('');
    try {
      const next = (await api.saveSettings({ clear_dart_api_key: true } as ClearDartPatch)) as SettingsWithDartFlag;
      setConfirmClear(false);
      onEditingChange(false);
      onChange('');
      onCleared(next);
      onNotify('OpenDART 인증키를 지웠어요.');
    } catch (e: any) {
      const msg = formatSaveError(e, '인증키를 지우지 못했어요. 잠시 뒤 다시 눌러 주세요.');
      setClearErr(msg);
      onNotify(msg, true);
    } finally {
      clearInFlight.current = false;
      setClearing(false);
    }
  };

  const showInput = !hasSavedKey || editing;

  return (
    <section style={{ display: 'flex', flexDirection: 'column', gap: 8 }}>
      <div style={{ display: 'flex', alignItems: 'center', gap: 6, fontSize: 13, fontWeight: 800, color: 'var(--ink)' }}>
        <KeyRound size={14} style={{ color: 'var(--accent)' }} aria-hidden="true" />
        <span>전자공시 OpenDART 인증키 (선택)</span>
      </div>

      {hasSavedKey && !editing && (
        <div className="fix3b-dart-saved-box" role="status" aria-live="polite">
          <span style={{ display: 'inline-flex', alignItems: 'center', gap: 6, fontWeight: 700, color: 'var(--ok)' }}>
            <CheckCircle2 size={15} aria-hidden="true" />
            <span>저장돼 있어요</span>
          </span>
          <div style={{ display: 'inline-flex', alignItems: 'center', gap: 6 }}>
            <button
              type="button"
              className="btn sm fix3b-focusable"
              style={{ fontSize: 12, minHeight: 28 }}
              disabled={clearing}
              onClick={() => {
                setConfirmClear(false);
                setClearErr('');
                onChange('');
                onEditingChange(true);
              }}
            >
              바꾸기
            </button>
            <button
              type="button"
              className="btn sm fix3b-focusable"
              style={{ fontSize: 12, minHeight: 28, color: 'var(--bad)', borderColor: 'var(--bad)' }}
              disabled={clearing}
              onClick={() => {
                setClearErr('');
                setConfirmClear(true);
              }}
            >
              <Trash2 size={12} aria-hidden="true" /> 지우기
            </button>
          </div>
        </div>
      )}

      {hasSavedKey && confirmClear && !editing && (
        <div className="fix3b-dart-confirm-box" role="alert">
          <div style={{ display: 'flex', alignItems: 'flex-start', gap: 6, fontWeight: 700, color: 'var(--bad)' }}>
            <AlertTriangle size={15} style={{ flexShrink: 0, marginTop: 2 }} aria-hidden="true" />
            <span>저장된 OpenDART 인증키를 지울까요? 지우면 공개 웹·공시 검색으로만 기업 자료를 모아요.</span>
          </div>
          <div style={{ display: 'flex', justifyContent: 'flex-end', gap: 6 }}>
            <button
              type="button"
              className="btn sm fix3b-focusable"
              style={{ fontSize: 12, minHeight: 28 }}
              disabled={clearing}
              onClick={() => {
                setConfirmClear(false);
                setClearErr('');
              }}
            >
              취소
            </button>
            <button
              type="button"
              className="btn sm fix3b-focusable"
              style={{ fontSize: 12, minHeight: 28, background: 'var(--bad)', borderColor: 'var(--bad)', color: 'var(--bg)' }}
              disabled={clearing}
              aria-busy={clearing}
              onClick={() => void handleConfirmClear()}
            >
              {clearing ? <Activity variant="button" label="인증키 지우는 중"/> : '지우기 확인'}
            </button>
          </div>
        </div>
      )}

      {clearErr && (
        <div className="fix3b-dart-err-box" role="alert">
          {clearErr}
        </div>
      )}

      {showInput && (
        <div style={{ display: 'flex', flexDirection: 'column', gap: 6 }}>
          <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', gap: 8 }}>
            <label
              htmlFor="opendart-api-key-input"
              style={{ fontSize: 12, fontWeight: 600, color: 'var(--soft)' }}
            >
              {hasSavedKey ? '새 OpenDART 인증키 입력' : 'OpenDART 인증키 (40자리)'}
            </label>
            {hasSavedKey && (
              <button
                type="button"
                className="btn ghost sm fix3b-focusable"
                style={{ fontSize: 12, minHeight: 26, color: 'var(--mute)' }}
                onClick={() => {
                  onChange('');
                  onEditingChange(false);
                }}
              >
                바꾸기 취소
              </button>
            )}
          </div>
          <input
            ref={inputRef}
            id="opendart-api-key-input"
            className="input fix3b-focusable"
            type="password"
            style={{ fontSize: 13 }}
            value={value}
            onChange={(e) => onChange(e.target.value)}
            placeholder={
              hasSavedKey
                ? '새 40자리 키를 입력하고 아래 설정 저장을 눌러 주세요'
                : '키 없이도 공개 웹·공시 검색으로 작동해요 (입력 시 재무제표 정밀 조회)'
            }
          />
        </div>
      )}

      <p style={{ margin: 0, fontSize: 12, color: 'var(--mute)', lineHeight: 1.5 }}>
        전자공시(<a href="https://opendart.fss.or.kr" target="_blank" rel="noreferrer">OpenDART</a>)는 금융감독원의 기업 공시·재무제표 조회 서비스예요. 무료 발급한 40자리 키를 넣으면 최근 공시 목록과 재무제표를 더 자세히 불러오고, 키는 이 컴퓨터에만 저장돼요.
      </p>
    </section>
  );
};
