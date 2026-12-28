import React, { useEffect, useId, useMemo, useRef, useState } from 'react';
import { AlertCircle, Check, Pencil, Plus, RotateCcw, Trash2 } from 'lucide-react';
import { getNumberSchema } from '../api_numbers';
import type { NumberSchema, SourceNumber } from '../types_numbers';
import { placeOf, type NumberEdit, type NumberSaved } from '../utils/numberRows';
import { registerSaveGuard } from '../utils/saveGuard';
import { Activity } from './motion/Activity';
import './SourceNumbersSection.css';
import './SourceFix4a.css';

interface Props {
  numbers: SourceNumber[];
  onChange: (edit: NumberEdit) => Promise<NumberSaved>;
  candidateNumbers?: string[];
  onQuickAddNumber?: (value: string) => Promise<void> | void;
}

const PUBLIC_CHOICE_HELP: Record<string, string> = {
  '그대로 써도 됨': '자소서·이력서·포트폴리오에 이 숫자를 그대로 넣을 수 있어요.',
  '비율로만': '민감한 원래 숫자 대신 비율·증감률처럼 바꿔서만 써요.',
  '쓰지 않음': '참고 기록으로만 남기고 어떤 서류에도 넣지 않아요.',
};

function explainPublicChoice(choice: string, confirmed: boolean): string {
  // 확인 전 숫자는 어디에도 쓰지 않는다: 넣을 수 있다고 말하기 전에 확인을 먼저 권한다
  if (!confirmed && !choice.includes('쓰지')) return '먼저 확인해 주세요. ‘확인됨’으로 바꾸기 전에는 서류에 쓰지 않아요.';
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
  // 고치는 숫자는 번호(id)로 기억한다: 위의 줄을 지우거나 다른 창의 글을 받아 차례가 바뀌어도 다른 숫자를 덮지 않게
  const [editing, setEditing] = useState<{ id: string; index: number; row: SourceNumber } | 'new' | null>(null);
  const foundAt = editing && editing !== 'new'
    ? (editing.id ? numbers.findIndex((n) => n.id === editing.id) : editing.index)
    : -1;
  const editingIndex: number | 'new' | null = editing === null ? null : foundAt >= 0 && numbers[foundAt] ? foundAt : 'new';
  const [draft, setDraft] = useState<DraftState>({
    value: '',
    meaning: '',
    basis: '',
    public: '',
    checked: '',
  });
  const openedRef = useRef('');
  const draftDirtyRef = useRef(false);
  draftDirtyRef.current = editing !== null && JSON.stringify(draft) !== openedRef.current;
  const savingRef = useRef<Promise<boolean> | null>(null);
  const guardId = useId();
  const [formError, setFormError] = useState('');
  const [saving, setSaving] = useState(false);
  const [quickAdding, setQuickAdding] = useState<string | null>(null);
  const [rowBusy, setRowBusy] = useState<{ key: string; kind: 'toggle' | 'delete' } | null>(null);
  const mountedRef = useRef(true);
  useEffect(() => {
    mountedRef.current = true;
    return () => {
      mountedRef.current = false;
    };
  }, []);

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
    if (editing !== null) {
      window.setTimeout(() => valueInputRef.current?.focus(), 0);
    }
  }, [editing]);

  // 적다 만 숫자가 있으면 카드를 옮기거나 창을 닫기 전에 묻는다. 저장이 나가 있으면 끝나기를 기다린다
  useEffect(() => registerSaveGuard(`numbers:${guardId}`, {
    isDirty: () => draftDirtyRef.current,
    flushNow: async () => (savingRef.current ? savingRef.current : false),
  }), [guardId]);

  const openForm = (next: DraftState, at: { id: string; index: number; row: SourceNumber } | 'new') => {
    setFormError('');
    openedRef.current = JSON.stringify(next);
    setDraft(next);
    setEditing(at);
  };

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
    openForm({ value: '', meaning: '', basis: '', public: defaultPublic, checked: unverifiedValue }, 'new');
  };

  const openEditForm = (idx: number) => {
    const cur = numbers[idx];
    if (!cur) return;
    openForm({
      value: cur.value || '',
      meaning: cur.meaning || '',
      basis: cur.basis || '',
      public: cur.public || defaultPublic,
      checked: cur.checked || unverifiedValue,
    }, { id: cur.id || '', index: idx, row: cur });
  };

  const closeForm = () => {
    setEditing(null);
    setFormError('');
    window.setTimeout(() => addBtnRef.current?.focus(), 0);
  };

  const handleSave = (e: React.FormEvent) => {
    e.preventDefault();
    if (savingRef.current) return;
    savingRef.current = saveDraft().finally(() => { savingRef.current = null; });
  };

  const saveDraft = async (): Promise<boolean> => {
    const val = draft.value.trim();
    const meaning = draft.meaning.trim();
    if (!val && !meaning) {
      setFormError('숫자나 무엇의 숫자인지 하나는 적어 주세요.');
      return false;
    }
    const typed = { value: val, meaning, basis: draft.basis.trim(), public: draft.public || defaultPublic };
    // 칸을 열 때 본 숫자를 함께 보낸다: 그사이 그 숫자가 바뀌었으면 여기 적은 것으로 덮기 전에 묻는다
    const row = typeof editingIndex === 'number' && editing && editing !== 'new' ? editing.row : undefined;
    setSaving(true);
    setFormError('');
    const saved = await onChange({
      form: true,
      row,
      ask: '이 칸에 적은 것으로 바꿀까요?',
      apply: (list) => {
        const at = row ? placeOf(list, row) : -1;
        if (at < 0) return [...list, { ...typed, id: '', checked: unverifiedValue }];
        return list.map((n, i) => (i === at ? { ...n, ...typed, checked: draft.checked || unverifiedValue } : n));
      },
    });
    setSaving(false);
    if (saved === 'saved') {
      draftDirtyRef.current = false;
      setEditing(null);
      return true;
    }
    setFormError(saved === 'kept'
      ? '저장된 숫자를 그대로 두었어요. 여기 적은 것은 남아 있어요. 그만두려면 취소를 눌러 주세요.'
      : '숫자를 저장하지 못했어요. 적은 글은 그대로 있으니 다시 눌러 주세요.');
    window.setTimeout(() => valueInputRef.current?.focus(), 0);
    return false;
  };

  const handleToggleChecked = async (idx: number) => {
    if (!verifiedValue || !unverifiedValue || rowBusy || saving) return;
    const cur = numbers[idx];
    if (!cur) return;
    const nextChecked = cur.checked === verifiedValue ? unverifiedValue : verifiedValue;
    if (nextChecked === verifiedValue && !(cur.basis || '').trim()) {
      const ok = window.confirm(
        '어떻게 쟀는지(근거)가 아직 비어 있어요. 면접에서 물을 수 있으니 근거를 적어 두는 편이 좋아요. 그래도 확인됨으로 표시할까요?'
      );
      if (!ok) return;
    }
    const rowKey = cur.id || String(idx);
    setRowBusy({ key: rowKey, kind: 'toggle' });
    try {
      await onChange({
        row: cur,
        ask: `그래도 '${nextChecked}'${nextChecked.endsWith('됨') ? '으로' : '로'} 표시할까요?`,
        apply: (list) => {
          const at = placeOf(list, cur);
          return list.map((n, i) => (i === at ? { ...n, checked: nextChecked } : n));
        },
      });
    } finally {
      if (mountedRef.current) setRowBusy((prev) => (prev?.key === rowKey ? null : prev));
    }
  };

  const handleQuickAdd = async (tok: string) => {
    if (quickAdding || saving || rowBusy) return;
    setQuickAdding(tok);
    try {
      if (onQuickAddNumber) {
        await onQuickAddNumber(tok);
      } else {
        await onChange({
          apply: (list) => [
            ...list,
            {
              id: '',
              value: tok,
              meaning: '',
              basis: '',
              checked: unverifiedValue || '확인 필요',
              public: defaultPublic || '그대로 써도 됨',
            },
          ],
        });
      }
    } finally {
      if (mountedRef.current) setQuickAdding(null);
    }
  };

  const handleDelete = async (idx: number) => {
    if (rowBusy || saving) return;
    const cur = numbers[idx];
    if (!cur) return;
    const label = cur.value || cur.meaning || '이 숫자';
    if (!window.confirm(`'${label}' 항목을 지울까요?`)) return;
    if (editingIndex === idx) setEditing(null);
    const rowKey = cur.id || String(idx);
    setRowBusy({ key: rowKey, kind: 'delete' });
    try {
      await onChange({
        row: cur,
        ask: '그래도 지울까요?',
        apply: (list) => {
          const at = placeOf(list, cur);
          return list.filter((_, i) => i !== at);
        },
      });
    } finally {
      if (mountedRef.current) setRowBusy((prev) => (prev?.key === rowKey ? null : prev));
    }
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
                disabled={quickAdding !== null || saving || Boolean(rowBusy)}
                aria-busy={quickAdding === tok}
                onClick={() => void handleQuickAdd(tok)}
              >
                {quickAdding === tok ? (
                  <Activity variant="button" label={`'${tok}' 넣는 중`} />
                ) : (
                  <>
                    <Plus size={12} aria-hidden="true" />
                    {`${tok} · 표에 넣기`}
                  </>
                )}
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
                  <fieldset disabled={saving}>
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
                        <strong>{draft.public || defaultPublic}</strong>: {explainPublicChoice(draft.public || defaultPublic, draft.checked === verifiedValue)}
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
                      <button type="submit" className="btn sm solid" disabled={saving} aria-busy={saving}>
                        {saving ? <Activity variant="button" label="저장하는 중" /> : '저장'}
                      </button>
                    </div>
                  </div>
                  </fieldset>
                </form>
              );
            }

            const rowKey = item.id || String(idx);
            const togglingThis = rowBusy?.key === rowKey && rowBusy.kind === 'toggle';
            const deletingThis = rowBusy?.key === rowKey && rowBusy.kind === 'delete';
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
                      aria-busy={togglingThis}
                      aria-label={
                        isVerified
                          ? `${item.value || item.meaning || '숫자'} 확인 필요로 되돌리기`
                          : `${item.value || item.meaning || '숫자'} 확인됨으로 표시`
                      }
                      disabled={saving || Boolean(rowBusy)}
                      onClick={() => void handleToggleChecked(idx)}
                    >
                      {togglingThis ? (
                        <Activity variant="button" label="저장하는 중" />
                      ) : isVerified ? (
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
                      disabled={saving || Boolean(rowBusy)}
                      onClick={() => {
                        if (draftDirtyRef.current && !window.confirm('적고 있던 숫자가 있어요. 저장하지 않고 이 숫자를 고칠까요?')) return;
                        openEditForm(idx);
                      }}
                    >
                      <Pencil size={12} /> 고치기
                    </button>
                    <button
                      type="button"
                      className="src-num-action-btn danger"
                      aria-label={`${item.value || item.meaning || '숫자'} 지우기`}
                      aria-busy={deletingThis}
                      disabled={saving || Boolean(rowBusy)}
                      onClick={() => handleDelete(idx)}
                    >
                      {deletingThis ? (
                        <Activity variant="button" label="지우는 중" />
                      ) : (
                        <>
                          <Trash2 size={12} /> 지우기
                        </>
                      )}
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
                    <span>{explainPublicChoice(item.public, item.checked === verifiedValue)}</span>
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
          <fieldset disabled={saving}>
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
                <strong>{draft.public || defaultPublic}</strong>: {explainPublicChoice(draft.public || defaultPublic, draft.checked === verifiedValue)}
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
              <button type="submit" className="btn sm solid" disabled={saving} aria-busy={saving}>
                {saving ? <Activity variant="button" label="저장하는 중" /> : '더하기'}
              </button>
            </div>
          </div>
          </fieldset>
        </form>
      )}
    </section>
  );
};
