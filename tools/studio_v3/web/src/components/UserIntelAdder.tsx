import React, { useRef, useState } from 'react';
import { FileText, FileUp, Plus, RefreshCw, X } from 'lucide-react';
import { addUserIntelFile, addUserIntelText } from '../api_target_extra';
import './TargetsExtra.css';

interface Props {
  targetId: string;
  disabled?: boolean;
  onAdded: () => Promise<void>;
  onNotify: (msg: string, isErr?: boolean) => void;
  onClose?: () => void;
}

export const UserIntelAdder: React.FC<Props> = ({
  targetId,
  disabled,
  onAdded,
  onNotify,
  onClose,
}) => {
  const [mode, setMode] = useState<'text' | 'file'>('text');
  const [title, setTitle] = useState('');
  const [url, setUrl] = useState('');
  const [text, setText] = useState('');
  const [file, setFile] = useState<File | null>(null);
  const [saving, setSaving] = useState(false);
  const [err, setErr] = useState('');
  const fileInputRef = useRef<HTMLInputElement>(null);

  const idPrefix = `user-intel-${targetId}`;

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    if (saving || disabled) return;
    setErr('');

    if (mode === 'text') {
      if (!text.trim()) {
        setErr('붙여 넣을 자료 내용을 입력해 주세요.');
        return;
      }
      if (url.trim() && !/^https?:\/\//i.test(url.trim())) {
        setErr('출처 주소는 http:// 또는 https://로 시작해야 해요.');
        return;
      }
      setSaving(true);
      try {
        await addUserIntelText(targetId, {
          title: title.trim() || '내가 넣은 기업 자료',
          text: text.trim(),
          url: url.trim() || undefined,
        });
        setTitle('');
        setUrl('');
        setText('');
        await onAdded();
        onNotify('직접 찾은 자료를 모아 둔 자료에 더했어요. 맞춰 보기와 기업 분석에 함께 써요.');
      } catch (ex: any) {
        const msg = ex?.message || '자료를 더하지 못했어요.';
        setErr(msg);
        onNotify(msg, true);
      } finally {
        setSaving(false);
      }
      return;
    }

    if (!file) {
      setErr('올릴 파일을 먼저 골라 주세요.');
      return;
    }
    setSaving(true);
    try {
      await addUserIntelFile(targetId, file, title.trim() || undefined);
      setTitle('');
      setFile(null);
      if (fileInputRef.current) fileInputRef.current.value = '';
      await onAdded();
      onNotify('올린 파일에서 글자를 뽑아 모아 둔 자료에 더했어요. 맞춰 보기와 기업 분석에 함께 써요.');
    } catch (ex: any) {
      const msg = ex?.message || '파일에서 글자를 뽑지 못했어요.';
      setErr(msg);
      onNotify(msg, true);
    } finally {
      setSaving(false);
    }
  };

  return (
    <form className="user-intel-box" onSubmit={handleSubmit} aria-label="내가 찾은 기업 자료 더하기">
      <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', gap: 8, flexWrap: 'wrap' }}>
        <div style={{ display: 'flex', flexDirection: 'column', gap: 2 }}>
          <strong style={{ fontSize: 13 }}>내가 찾은 기업 자료 더하기</strong>
          <span style={{ fontSize: 12, color: 'var(--soft)' }}>
            사업보고서·IR 자료·기사·메모를 더해 두면 '내가 넣은 자료'로 표시되고, 숫자 맞춰 보기와 기업 분석에 함께 쓰여요.
          </span>
        </div>
        {onClose && (
          <button
            type="button"
            className="fix4b-btn"
            onClick={onClose}
            aria-label="자료 더하기 닫기"
          >
            <X size={13} aria-hidden="true" /> 닫기
          </button>
        )}
      </div>

      <div style={{ display: 'flex', gap: 6, flexWrap: 'wrap' }} role="tablist" aria-label="자료 추가 방식">
        <button
          type="button"
          role="tab"
          aria-selected={mode === 'text'}
          className={`fix4b-btn${mode === 'text' ? ' primary' : ''}`}
          disabled={saving}
          onClick={() => {
            setMode('text');
            setErr('');
          }}
        >
          <FileText size={13} aria-hidden="true" /> 글 붙여 넣기
        </button>
        <button
          type="button"
          role="tab"
          aria-selected={mode === 'file'}
          className={`fix4b-btn${mode === 'file' ? ' primary' : ''}`}
          disabled={saving}
          onClick={() => {
            setMode('file');
            setErr('');
          }}
        >
          <FileUp size={13} aria-hidden="true" /> 파일 올리기
        </button>
      </div>

      {err && (
        <div
          role="alert"
          style={{
            padding: '8px 10px',
            border: '1px solid var(--bad)',
            background: 'var(--bad-soft)',
            fontSize: 12,
            fontWeight: 600,
            color: 'var(--ink)',
          }}
        >
          {err}
        </div>
      )}

      {mode === 'text' ? (
        <>
          <div className="user-intel-grid">
            <div>
              <label htmlFor={`${idPrefix}-title`} className="user-intel-label">
                자료 제목
              </label>
              <input
                id={`${idPrefix}-title`}
                className="input"
                value={title}
                disabled={saving || disabled}
                onChange={(e) => setTitle(e.target.value)}
                placeholder="예: 2025년 사업보고서 실적 요약"
              />
            </div>
            <div>
              <label htmlFor={`${idPrefix}-url`} className="user-intel-label">
                출처 주소 (선택)
              </label>
              <input
                id={`${idPrefix}-url`}
                className="input"
                value={url}
                disabled={saving || disabled}
                onChange={(e) => setUrl(e.target.value)}
                placeholder="https://..."
              />
            </div>
          </div>

          <div>
            <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: 4 }}>
              <label htmlFor={`${idPrefix}-text`} className="user-intel-label" style={{ marginBottom: 0 }}>
                자료 내용 *
              </label>
              <span style={{ fontSize: 12, color: 'var(--soft)' }}>{text.length.toLocaleString()}자</span>
            </div>
            <textarea
              id={`${idPrefix}-text`}
              className="textarea"
              rows={5}
              value={text}
              disabled={saving || disabled}
              onChange={(e) => setText(e.target.value)}
              placeholder="매출·영업이익·신사업 투자·공시 내용 등 직접 찾은 기업 자료를 붙여 넣어 주세요."
            />
          </div>
        </>
      ) : (
        <div className="user-intel-grid">
          <div>
            <label htmlFor={`${idPrefix}-file-title`} className="user-intel-label">
              자료 제목 (선택 · 비우면 파일 이름을 써요)
            </label>
            <input
              id={`${idPrefix}-file-title`}
              className="input"
              value={title}
              disabled={saving || disabled}
              onChange={(e) => setTitle(e.target.value)}
              placeholder="예: IR 발표 자료"
            />
          </div>
          <div>
            <label htmlFor={`${idPrefix}-file`} className="user-intel-label">
              파일 고르기 (TXT · MD · PDF · DOCX · PPTX)
            </label>
            <input
              ref={fileInputRef}
              id={`${idPrefix}-file`}
              type="file"
              accept=".txt,.md,.pdf,.docx,.pptx"
              disabled={saving || disabled}
              onChange={(e) => {
                setFile(e.target.files?.[0] || null);
                setErr('');
              }}
              style={{ fontSize: 12.5, width: '100%' }}
            />
            <div style={{ fontSize: 12, color: 'var(--soft)', marginTop: 4 }}>
              파일에서 글자를 뽑는 일은 이 컴퓨터 안에서만 해요.
            </div>
          </div>
        </div>
      )}

      <div style={{ display: 'flex', justifyContent: 'flex-end', gap: 8 }}>
        <button
          type="submit"
          className="fix4b-btn primary"
          disabled={saving || disabled || (mode === 'text' ? !text.trim() : !file)}
        >
          {saving ? <RefreshCw size={12} className="spin" aria-hidden="true" /> : <Plus size={13} aria-hidden="true" />}
          {saving ? '추가하고 있어요…' : '모아 둔 자료에 더하기'}
        </button>
      </div>
    </form>
  );
};
