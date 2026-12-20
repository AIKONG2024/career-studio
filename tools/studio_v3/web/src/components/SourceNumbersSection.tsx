import React, { useEffect, useMemo, useRef, useState } from 'react';
import { AlertCircle, Check, Pencil, Plus, RotateCcw, Trash2 } from 'lucide-react';
import { getNumberSchema } from '../api_numbers';
import type { NumberSchema, SourceNumber } from '../types_numbers';
import './SourceNumbersSection.css';
import './SourceFix4a.css';

interface Props {
  numbers: SourceNumber[];
  onChange: (nextNumbers: SourceNumber[]) => Promise<void> | void;
  candidateNumbers?: string[];
  onQuickAddNumber?: (value: string) => Promise<void> | void;
}

const PUBLIC_CHOICE_HELP: Record<string, string> = {
  '그대로 써도 됨': '자소서·이력서·포트폴리오에 이 숫자를 그대로 넣을 수 있어요.',
  '비율로만': '민감한 원래 숫자 대신 비율·증감률처럼 바꿔서만 써요.',
  '쓰지 않음': '참고 기록으로만 남기고 어떤 서류에도 넣지 않아요.',
};

function explainPublicChoice(choice: string): string {
  if (PUBLIC_CHOICE_HELP[choice]) return PUBLIC_CHOICE_HELP[choice];
  if (choice.includes('비율')) return PUBLIC_CHOICE_HELP['비율로만'];
  if (choice.includes('쓰지')) return PUBLIC_CHOICE_HELP['쓰지 않음'];
  return PUBLIC_CHOICE_HELP['그대로 써도 됨'];
}

interface DraftState {
  value: string;
  meaning: string;
  basis: string;
  public: string;
  checked: string;
}

export const SourceNumbersSection: React.FC<Props> = ({
  numbers,
  onChange,
  candidateNumbers = [],
  onQuickAddNumber,
}) => {
  const [schema, setSchema] = useState<NumberSchema | null>(null);
  const [editingIndex, setEditingIndex] = useState<number | 'new' | null>(null);
  const [draft, setDraft] = useState<DraftState>({
    value: '',
    meaning: '',
    basis: '',
    public: '',
    checked: '',
  });
  const [formError, setFormError] = useState('');
  const [saving, setSaving] = useState(false);
  const [quickAdding, setQuickAdding] = useState<string | null>(null);

  const addBtnRef = useRef<HTMLButtonElement>(null);
  const valueInputRef = useRef<HTMLInputElement>(null);

  useEffect(() => {
    let alive = true;
    getNumberSchema()
      .then((s) => {
        if (alive) setSchema(s);
      })
      .catch(() => {
        // 양식 읽기 실패 시 빈 상태 유지
      });
    return () => {
      alive = false;
    };
  }, []);

  useEffect(() => {
    if (editingIndex !== null) {
      window.setTimeout(() => valueInputRef.current?.focus(), 0);
    }
  }, [editingIndex]);

  const fieldMap = useMemo(() => {
    const map: Record<string, { label: string; ask?: string }> = {};
    for (const f of schema?.fields || []) {
      map[f.key] = { label: f.label, ask: f.ask };
    }
    return map;
  }, [schema]);

  const verifiedValue = schema?.checks?.[0] || '';
  const unverifiedValue = schema?.checks?.[1] || schema?.checks?.[0] || '';
  const publicChoices = schema?.publics || [];
  const defaultPublic = publicChoices[0] || '';

  const openAddForm = () => {
    setFormError('');
    setDraft({
      value: '',
      meaning: '',
      basis: '',
      public: defaultPublic,
      checked: unverifiedValue,
    });
    setEditingIndex('new');
  };

  const openEditForm = (idx: number) => {
    const cur = numbers[idx];
    if (!cur) return;
    setFormError('');
    setDraft({
      value: cur.value || '',
      meaning: cur.meaning || '',
      basis: cur.basis || '',
      public: cur.public || defaultPublic,
      checked: cur.checked || unverifiedValue,
    });
    setEditingIndex(idx);
  };

  const closeForm = () => {
    setEditingIndex(null);
    setFormError('');
    window.setTimeout(() => addBtnRef.current?.focus(), 0);
  };

  const handleSave = async (e: React.FormEvent) => {
    e.preventDefault();
    const val = draft.value.trim();
    const meaning = draft.meaning.trim();
    if (!val && !meaning) {
      setFormError('숫자나 무엇의 숫자인지 하나는 적어 주세요.');
      return;
    }
    setSaving(true);
    setFormError('');
    try {
      const next = [...numbers];
      if (editingIndex === 'new') {
        next.push({
          id: '',
          value: val,
          meaning,
          basis: draft.basis.trim(),
          checked: unverifiedValue,
          public: draft.public || defaultPublic,
        });
      } else if (typeof editingIndex === 'number' && next[editingIndex]) {
        next[editingIndex] = {
          ...next[editingIndex],
          value: val,
          meaning,
          basis: draft.basis.trim(),
          checked: draft.checked || unverifiedValue,
          public: draft.public || defaultPublic,
        };
      }
      await onChange(next);
      setEditingIndex(null);
    } catch (err: any) {
      setFormError(err?.message || '숫자를 저장하지 못했어요.');
    } finally {
      setSaving(false);
    }
  };

  const handleToggleChecked = async (idx: number) => {
    if (!verifiedValue || !unverifiedValue) return;
    const cur = numbers[idx];
    if (!cur) return;
    const nextChecked = cur.checked === verifiedValue ? unverifiedValue : verifiedValue;
    if (nextChecked === verifiedValue && !(cur.basis || '').trim()) {
      const ok = window.confirm(
        '어떻게 쟀는지(근거)가 아직 비어 있어요. 면접에서 물을 수 있으니 근거를 적어 두는 편이 좋아요. 그래도 확인됨으로 표시할까요?'
      );
      if (!ok) return;
    }
    const next = numbers.map((item, i) => (i === idx ? { ...item, checked: nextChecked } : item));
    await onChange(next);
  };

  const handleQuickAdd = async (tok: string) => {
    if (quickAdding || saving) return;
    setQuickAdding(tok);
    try {
      if (onQuickAddNumber) {
        await onQuickAddNumber(tok);
      } else {
        const next: SourceNumber[] = [
          ...numbers,
          {
            id: '',
            value: tok,
            meaning: '',
            basis: '',
            checked: unverifiedValue || '확인 필요',
            public: defaultPublic || '그대로 써도 됨',
          },
        ];
        await onChange(next);
      }
    } finally {
      setQuickAdding(null);
    }
  };

  const handleDelete = async (idx: number) => {
    const cur = numbers[idx];
    if (!cur) return;
    const label = cur.value || cur.meaning || '이 숫자';
    if (!window.confirm(`'${label}' 항목을 지울까요?`)) return;
    const next = numbers.filter((_, i) => i !== idx);
    if (editingIndex === idx) setEditingIndex(null);
    await onChange(next);
  };

  const handleFormKeyDown = (e: React.KeyboardEvent) => {
    if (e.key === 'Escape') {
      e.preventDefault();
      closeForm();
    }
  };

  const unverifiedCount = numbers.filter((n) => n.checked !== verifiedValue).length;

  return (
    <section className="src-nums" aria-label="숫자와 근거">
      <div className="src-nums-head">
        <div className="src-nums-title">
          <span>숫자와 근거</span>
          <span className="src-nums-count">
            {numbers.length}개{unverifiedCount > 0 ? ` · ${unverifiedValue} ${unverifiedCount}개` : ''}
          </span>
        </div>
        {editingIndex === null && (
          <button
            ref={addBtnRef}
            type="button"
            className="btn sm"
            onClick={openAddForm}
          >
            <Plus size={12} /> 숫자 더하기
          </button>
        )}
      </div>

      <p className="src-nums-hint">
        확인이 필요한 숫자는 자소서·이력서·포트폴리오에 쓰지 않아요. 숫자는 이 표에만 적어 두고, 어떻게 쟀는지 확인한 뒤 ‘확인됨’으로 바꿔 주세요.
      </p>

      {candidateNumbers.length > 0 && (
        <div className="fix4a-num-candidates" role="region" aria-label="글에서 찾은 숫자 후보">
          <p className="fix4a-num-candidates-title">
            위 <strong>‘바뀐 모습(글)’</strong>에 표에 아직 없는 숫자가 있어요. 글 속 숫자는 스스로 옮기지 않으니, 필요한 것만 하나씩 <strong>‘표에 넣기’</strong>를 눌러 담아 주세요 (언제나 ‘확인 필요’로 들어가요).
          </p>
          <div className="fix4a-num-candidates-row">
            {candidateNumbers.map((tok) => (
              <button
                key={tok}
                type="button"
                className="fix4a-num-add-chip"
                disabled={quickAdding !== null || saving}
                onClick={() => void handleQuickAdd(tok)}
              >
                <Plus size={12} aria-hidden="true" />
                {quickAdding === tok ? `'${tok}' 넣는 중…` : `${tok} · 표에 넣기`}
              </button>
            ))}
          </div>
        </div>
      )}

      {numbers.length === 0 && editingIndex !== 'new' && (
        <div className="src-nums-empty">
          아직 표에 적어 둔 숫자가 없어요. 전후 변화나 규모가 있으면 더해 두고, 어떻게 쟀는지 확인한 뒤 서류에 써 보세요.
        </div>
      )}

      {numbers.length > 0 && (
        <div className="src-nums-list">
          {numbers.map((item, idx) => {
            const isVerified = Boolean(verifiedValue) && item.checked === verifiedValue;
            if (editingIndex === idx) {
              return (
                <form
                  key={item.id || idx}
                  className="src-num-form"
                  onSubmit={handleSave}
                  onKeyDown={handleFormKeyDown}
                >
                  <div className="src-num-form-grid">
                    <label className="src-num-field">
                      <span className="src-num-label">{fieldMap.value?.label || '숫자'}</span>
                      <input
                        ref={valueInputRef}
                        className="input"
                        value={draft.value}
                        placeholder={fieldMap.value?.ask || ''}
                        onChange={(e) => setDraft({ ...draft, value: e.target.value })}
                      />
                    </label>
                    <label className="src-num-field">
                      <span className="src-num-label">{fieldMap.meaning?.label || '무엇의 숫자인가'}</span>
                      <input
                        className="input"
                        value={draft.meaning}
                        placeholder="예: 불량률 감소, 처리 시간 단축"
                        onChange={(e) => setDraft({ ...draft, meaning: e.target.value })}
                      />
                    </label>
                  </div>
                  <label className="src-num-field">
                    <span className="src-num-label">{fieldMap.basis?.label || '어떻게 쟀나'}</span>
                    <input
                      className="input"
                      value={draft.basis}
                      placeholder={fieldMap.basis?.ask || ''}
                      onChange={(e) => setDraft({ ...draft, basis: e.target.value })}
                    />
                  </label>
                  <div className="src-num-form-grid">
                    <label className="src-num-field">
                      <span className="src-num-label">{fieldMap.public?.label || '써도 되나'}</span>
                      <select
                        className="select"
                        value={draft.public}
                        onChange={(e) => setDraft({ ...draft, public: e.target.value })}
                      >
                        {publicChoices.map((p) => (
                          <option key={p} value={p}>{p}</option>
                        ))}
                      </select>
                      <p className="fix4a-public-help">
                        <strong>{draft.public || defaultPublic}</strong>: {explainPublicChoice(draft.public || defaultPublic)}
                      </p>
                    </label>
                    <label className="src-num-field">
                      <span className="src-num-label">{fieldMap.checked?.label || '확인'}</span>
                      <select
                        className="select"
                        value={draft.checked}
                        onChange={(e) => setDraft({ ...draft, checked: e.target.value })}
                      >
                        {(schema?.checks || []).map((c) => (
                          <option key={c} value={c}>{c}</option>
                        ))}
                      </select>
                    </label>
                  </div>
                  {formError && <div className="src-num-err" role="alert">{formError}</div>}
                  <div className="src-num-form-foot">
                    <span className="src-nums-hint">Esc를 누르면 닫혀요.</span>
                    <div className="src-num-actions">
                      <button type="button" className="btn sm" onClick={closeForm} disabled={saving}>
                        취소
                      </button>
                      <button type="submit" className="btn sm solid" disabled={saving}>
                        저장
                      </button>
                    </div>
                  </div>
                </form>
              );
            }

            return (
              <div
                key={item.id || idx}
                className={`src-num-card ${isVerified ? 'is-verified' : 'is-unverified'}`}
              >
                <div className="src-num-top">
                  <div className="src-num-main">
                    <span className="src-num-value">{item.value || '(숫자 없음)'}</span>
                    {item.meaning && <span className="src-num-meaning">{item.meaning}</span>}
                    <span className={`fix4a-num-status-pill ${isVerified ? 'verified' : 'unverified'}`}>
                      {isVerified ? <Check size={12} aria-hidden="true" /> : <AlertCircle size={12} aria-hidden="true" />}
                      {item.checked || unverifiedValue || '확인 필요'}
                    </span>
                  </div>
                  <div className="src-num-actions">
                    <button
                      type="button"
                      className={`fix4a-num-toggle-btn ${isVerified ? 'is-revert' : ''}`}
                      aria-pressed={isVerified}
                      aria-label={
                        isVerified
                          ? `${item.value || item.meaning || '숫자'} 확인 필요로 되돌리기`
                          : `${item.value || item.meaning || '숫자'} 확인됨으로 표시`
                      }
                      onClick={() => void handleToggleChecked(idx)}
                    >
                      {isVerified ? (
                        <>
                          <RotateCcw size={12} aria-hidden="true" /> 확인 필요로 되돌리기
                        </>
                      ) : (
                        <>
                          <Check size={12} aria-hidden="true" /> 확인됨으로 표시
                        </>
                      )}
                    </button>
                    <button
                      type="button"
                      className="src-num-action-btn"
                      aria-label={`${item.value || item.meaning || '숫자'} 고치기`}
                      onClick={() => openEditForm(idx)}
                    >
                      <Pencil size={12} /> 고치기
                    </button>
                    <button
                      type="button"
                      className="src-num-action-btn danger"
                      aria-label={`${item.value || item.meaning || '숫자'} 지우기`}
                      onClick={() => handleDelete(idx)}
                    >
                      <Trash2 size={12} /> 지우기
                    </button>
                  </div>
                </div>
                <div className="src-num-basis">
                  {item.basis
                    ? `${fieldMap.basis?.label || '어떻게 쟀나'}: ${item.basis}`
                    : '어떻게 쟀는지 아직 적지 않았어요.'}
                </div>
                {item.public && (
                  <div className="src-num-meta">
                    <span className="src-num-public">{item.public}</span>
                    <span>{explainPublicChoice(item.public)}</span>
                  </div>
                )}
              </div>
            );
          })}
        </div>
      )}

      {editingIndex === 'new' && (
        <form
          className="src-num-form"
          onSubmit={handleSave}
          onKeyDown={handleFormKeyDown}
        >
          <div className="src-num-form-grid">
            <label className="src-num-field">
              <span className="src-num-label">{fieldMap.value?.label || '숫자'}</span>
              <input
                ref={valueInputRef}
                className="input"
                value={draft.value}
                placeholder={fieldMap.value?.ask || ''}
                onChange={(e) => setDraft({ ...draft, value: e.target.value })}
              />
            </label>
            <label className="src-num-field">
              <span className="src-num-label">{fieldMap.meaning?.label || '무엇의 숫자인가'}</span>
              <input
                className="input"
                value={draft.meaning}
                placeholder="예: 불량률 감소, 처리 시간 단축"
                onChange={(e) => setDraft({ ...draft, meaning: e.target.value })}
              />
            </label>
          </div>
          <label className="src-num-field">
            <span className="src-num-label">{fieldMap.basis?.label || '어떻게 쟀나'}</span>
            <input
              className="input"
              value={draft.basis}
              placeholder={fieldMap.basis?.ask || ''}
              onChange={(e) => setDraft({ ...draft, basis: e.target.value })}
            />
          </label>
          <label className="src-num-field">
            <span className="src-num-label">{fieldMap.public?.label || '써도 되나'}</span>
            <select
              className="select"
              value={draft.public}
              onChange={(e) => setDraft({ ...draft, public: e.target.value })}
            >
              {publicChoices.map((p) => (
                <option key={p} value={p}>{p}</option>
              ))}
            </select>
            <div className="fix4a-public-help">
              <div>
                <strong>{draft.public || defaultPublic}</strong>: {explainPublicChoice(draft.public || defaultPublic)}
              </div>
              <div style={{ marginTop: 4 }}>
                · 그대로 써도 됨: 서류에 그대로 넣음 · 비율로만: 민감한 값 대신 증감률·비율로만 · 쓰지 않음: 서류에 넣지 않음
              </div>
            </div>
          </label>
          {formError && <div className="src-num-err" role="alert">{formError}</div>}
          <div className="src-num-form-foot">
            <span className="src-nums-hint">
              처음에는 &lsquo;{unverifiedValue || '확인 필요'}&rsquo;로 저장돼요. 근거를 확인한 뒤 바꿀 수 있어요. (Esc 취소)
            </span>
            <div className="src-num-actions">
              <button type="button" className="btn sm" onClick={closeForm} disabled={saving}>
                취소
              </button>
              <button type="submit" className="btn sm solid" disabled={saving}>
                더하기
              </button>
            </div>
          </div>
        </form>
      )}
    </section>
  );
};
