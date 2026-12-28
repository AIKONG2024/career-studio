import { Activity } from './motion/Activity';
import React, { useEffect, useRef, useState } from 'react';
import { ConflictError, keepalivePut, req } from '../api';
import type { TargetItem } from '../types';
import { registerSaveGuard } from '../utils/saveGuard';

const RESULTS = ['제출', '서류 합격', '면접', '최종 합격', '불합격'];
const LABELS = { result: '지원 결과', interview_date: '면접 날짜' };
type Field = keyof typeof LABELS;

/** 지원 결과와 면접 날짜. 고르는 즉시 저장한다. */
export const TargetResult: React.FC<{
  target: TargetItem;
  onSaved: () => Promise<void>;
  onNotify: (message: string, isError?: boolean) => void;
}> = ({ target, onSaved, onNotify }) => {
  const [busy, setBusy] = useState(false);
  const result = target.result?.result || '';
  const date = target.result?.interview_date || '';
  const path = `/targets/${encodeURIComponent(target.id)}/result`;
  const dateRef = useRef<HTMLInputElement>(null);
  const savedDate = useRef(date);
  const savingRef = useRef<Promise<void> | null>(null);
  useEffect(() => { savedDate.current = date; }, [date]);

  // 바꾼 칸 하나와 그 칸에서 보고 있던 값만 보낸다. 둘 다 보내면 다른 창이 바꾼 나머지 칸이 이 창의 옛 값으로 돌아간다
  const send = async (field: Field, value: string, seen: string) => {
    try {
      await req('PUT', path, { [field]: value, seen: { [field]: seen } });
      if (field === 'interview_date') savedDate.current = value;
    } catch (e) {
      if (!(e instanceof ConflictError)) throw e;
      const theirs: string = e.current?.result?.[field] || '';
      const name = LABELS[field];
      if (window.confirm(`다른 창에서 ${name}를 먼저 바꿨어요(지금 저장된 것: ${theirs || '비어 있음'}). 이 창의 것(${value || '비어 있음'})으로 바꿀까요?`)) {
        return send(field, value, theirs);
      }
      if (field === 'interview_date') {
        savedDate.current = theirs;
        if (dateRef.current) dateRef.current.value = theirs;
      }
    }
    await onSaved();
  };

  const save = (field: Field, value: string, seen: string) => {
    setBusy(true);
    savingRef.current = send(field, value, seen)
      .catch(() => onNotify('지원 결과를 저장하지 못했어요.', true))
      .finally(() => {
        savingRef.current = null;
        setBusy(false);
      });
    return savingRef.current;
  };

  // 다 적은 날짜만 저장한다. 적다 만 날짜는 값이 비어 보여, 그대로 보내면 있던 날짜가 지워진다
  const unsavedDate = () => {
    const el = dateRef.current;
    return el && !el.validity.badInput && el.value !== savedDate.current ? el.value : null;
  };
  const saveDate = async () => {
    const next = unsavedDate();
    if (next !== null) await save('interview_date', next, savedDate.current);
  };
  const leaveDate = () => {
    if (dateRef.current?.validity.badInput) {
      onNotify(`면접 날짜를 다 적거나 모두 지워 주세요.${savedDate.current ? ` 지금은 앞서 적은 날짜(${savedDate.current})가 남아 있어요.` : ''}`, true);
    }
    void saveDate();
  };
  const guard = useRef({ unsavedDate, saveDate });
  guard.current = { unsavedDate, saveDate };

  useEffect(() => {
    const isDirty = () => Boolean(dateRef.current?.validity.badInput) || guard.current.unsavedDate() !== null;
    return registerSaveGuard(`target-result:${target.id}`, {
      isDirty,
      flushNow: async () => {
        await savingRef.current;
        await guard.current.saveDate();
        return !isDirty();
      },
      flushKeepalive: () => {
        const next = guard.current.unsavedDate();
        if (next !== null) keepalivePut(path, { interview_date: next, seen: { interview_date: savedDate.current } });
      },
    });
  }, [target.id]);

  return (
    <section className="panel" style={{ flexDirection: 'row', flexWrap: 'wrap', alignItems: 'center', gap: 12 }}>
      <label style={{ display: 'inline-flex', alignItems: 'center', gap: 6, whiteSpace: 'nowrap', fontSize: 'max(12px, 0.86rem)' }}>
        지원 결과
        <select className="input" style={{ width: 'auto' }} disabled={busy} value={result} onChange={(e) => void save('result', e.target.value, result)}>
          <option value="">아직 없어요</option>
          {RESULTS.map((r) => (
            <option key={r} value={r}>{r}</option>
          ))}
        </select>
      </label>
      <label style={{ display: 'inline-flex', alignItems: 'center', gap: 6, whiteSpace: 'nowrap', fontSize: 'max(12px, 0.86rem)' }}>
        면접 날짜
        <input
          ref={dateRef}
          className="input"
          type="date"
          style={{ width: 'auto' }}
          disabled={busy}
          key={`${target.id}:${date}`}
          defaultValue={date}
          onBlur={leaveDate}
        />
      </label>
      {busy && <Activity label="지원 결과 저장 중" />}
    </section>
  );
};
