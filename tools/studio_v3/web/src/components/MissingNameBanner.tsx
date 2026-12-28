import { Activity } from './motion/Activity';
import React, { useRef, useState } from 'react';
import { AlertCircle } from 'lucide-react';
import { api } from '../api';
import { formatSaveError } from '../utils/saveGuard';

export const SETTINGS_SAVED_EVENT = 'jaso:settings-saved';

interface Props {
  name?: string;
  onNotify: (msg: string, isErr?: boolean) => void;
}

/** 이름이 비었을 때 그 자리에서 적어요. 저장하는 길은 설정의 이름 칸과 같아요 */
export const MissingNameBanner: React.FC<Props> = ({ name, onNotify }) => {
  const [value, setValue] = useState('');
  const busyRef = useRef(false);
  const [saving, setSaving] = useState(false);
  if ((name || '').trim()) return null;

  const save = async () => {
    const next = value.trim();
    if (!next || busyRef.current) return;
    busyRef.current = true;
    setSaving(true);
    try {
      // 서버는 보낸 칸만 바꿔요
      const settings = await api.saveSettings({ profile: { name: next } } as Parameters<typeof api.saveSettings>[0]);
      window.dispatchEvent(new CustomEvent(SETTINGS_SAVED_EVENT, { detail: settings }));
      onNotify('이름을 저장했어요.');
    } catch (e) {
      onNotify(formatSaveError(e, '이름을 저장하지 못했어요.'), true);
    } finally {
      busyRef.current = false;
      setSaving(false);
    }
  };

  return (
    <div
      style={{
        display: 'flex',
        alignItems: 'center',
        flexWrap: 'wrap',
        gap: 8,
        padding: '6px 11px',
        border: '1px solid var(--warn)',
        background: 'var(--soft-bg)',
        fontSize: 'max(12px, 0.82rem)',
        color: 'var(--ink)',
      }}
    >
      <AlertCircle size={14} aria-hidden="true" style={{ color: 'var(--warn)', flexShrink: 0 }} />
      <label htmlFor="missing-name-input">이름이 비어 있으면 PDF의 이름 자리가 비어 나와요.</label>
      <input
        id="missing-name-input"
        className="input"
        style={{ flex: 1, minWidth: 140, minHeight: 28 }}
        placeholder="이름을 적어 주세요"
        value={value} readOnly={saving}
        onChange={(e) => setValue(e.target.value)}
        onBlur={() => void save()}
        onKeyDown={(e) => { if (e.key === 'Enter' && !e.nativeEvent.isComposing) void save(); }}
      />
      {saving && <Activity label="이름 저장 중" />}
    </div>
  );
};
