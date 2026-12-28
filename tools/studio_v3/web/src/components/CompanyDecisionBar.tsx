import React, { useEffect, useId, useRef, useState, type CSSProperties } from 'react';
import { api, ConflictError, keepalivePut } from '../api';
import type { DecisionStatus, TargetItem } from '../types';
import { PauseTimer } from '../utils/autosave';
import { characterCount } from '../utils/requestReview';
import { enqueueRecordSave, formatSaveError, registerSaveGuard, type SaveStatus } from '../utils/saveGuard';
import { useSavedAgain } from '../utils/savedAgain';
import { ConflictBanner } from './ConflictBanner';
import { EiBadge, type EiTone } from './intelligence/EiKit';
import { SaveStatusBadge } from './SaveStatusBadge';

export const DECISIONS: readonly { id: DecisionStatus; label: string; tone: EiTone }[] = [
  { id: '', label: '결정 전', tone: 'idle' },
  { id: 'go', label: '적극 지원', tone: 'ok' },
  { id: 'focus', label: '전략 집중', tone: 'info' },
  { id: 'hold', label: '보류 검토', tone: 'watch' },
];
export const decisionOf = (status?: string) => DECISIONS.find((d) => d.id === status) || DECISIONS[0];

/** 서버(target_decision.py)의 한도와 같다. 넘친 글은 자르지 않고 알린다 */
export const MEMO_LIMIT = 500;
const savedShape = (text: string) => text.normalize('NFC').trim();

type Mine = { decision_status: DecisionStatus; decision_memo: string };
type Field = keyof Mine;
const read = (t: TargetItem): Mine => ({ decision_status: decisionOf(t.decision_status).id, decision_memo: t.decision_memo || '' });
/** 예전 서버의 답처럼 칸이 없어도 '비어 있음'과 같게 견준다 */
const asBase = (t: TargetItem): TargetItem => ({ ...t, ...read(t) });

/** 지원할지 말지는 사용자가 정한다. 이 결정은 조사나 쓰기를 막지 않는다. 지원할 곳마다 새로 만든다(key) */
export const CompanyDecisionBar: React.FC<{
  target: TargetItem;
  onReload: () => Promise<void>;
  onNotify: (msg: string, isErr?: boolean) => void;
}> = ({ target, onReload, onNotify }) => {
  const id = useId();
  const [draft, setDraft] = useState<Mine>(() => read(target));
  const draftRef = useRef(draft);
  const dirty = useRef(new Set<Field>());
  const base = useRef(asBase(target));
  const mounted = useRef(true);
  const [status, setStatus] = useState<SaveStatus>('saved');
  const statusRef = useRef<SaveStatus>('saved');
  const [hint, setHint] = useState('');
  useSavedAgain(status);
  const [touched, setTouched] = useState(false);
  const [timer] = useState(() => new PauseTimer());
  const [conflict, setConflict] = useState<TargetItem | null>(null);
  const conflictRef = useRef<TargetItem | null>(null);
  const showConflict = (value: TargetItem | null) => {
    conflictRef.current = value;
    setConflict(value);
  };
  const put = (next: Mine) => {
    draftRef.current = next;
    setDraft(next);
  };
  const mark = (next: SaveStatus, why = '') => {
    statusRef.current = next;
    setStatus(next);
    setHint(why);
  };

  useEffect(() => {
    mounted.current = true;
    return () => {
      mounted.current = false;
      timer.stop();
    };
  }, [timer]);

  useEffect(() => {
    if (dirty.current.size || conflictRef.current) return;
    base.current = asBase(target);
    const saved = read(target);
    const now = draftRef.current;
    // 끝의 빈칸만 다르면 쓰던 자리를 지킨다
    if (now.decision_status === saved.decision_status && savedShape(now.decision_memo) === savedShape(saved.decision_memo)) return;
    put(saved);
  }, [target.decision_status, target.decision_memo, target.updated_at]);

  const tooLong = () => characterCount(savedShape(draftRef.current.decision_memo)) > MEMO_LIMIT;
  const waiting = (): Partial<Mine> => {
    const now = draftRef.current;
    const patch: Partial<Mine> = {};
    if (dirty.current.has('decision_status')) patch.decision_status = now.decision_status;
    if (dirty.current.has('decision_memo') && !tooLong()) patch.decision_memo = savedShape(now.decision_memo);
    return patch;
  };

  const save = async (silent = true): Promise<boolean> => {
    timer.stop();
    if (conflictRef.current) return false;
    if (!dirty.current.size) return true;
    mark('saving');
    try {
      const wrote = await enqueueRecordSave('target:' + target.id, async () => {
        if (conflictRef.current) return false;
        // 앞선 저장을 기다리는 사이에 바꾼 것까지 담는다
        const patch = waiting();
        if (!Object.keys(patch).length) return false;
        base.current = asBase(await api.updateTarget(base.current, patch));
        const now = draftRef.current;
        if (patch.decision_status === now.decision_status) dirty.current.delete('decision_status');
        if (patch.decision_memo === savedShape(now.decision_memo)) dirty.current.delete('decision_memo');
        return true;
      });
      if (!mounted.current) return !dirty.current.size;
      if (dirty.current.has('decision_memo') && tooLong()) {
        const msg = `결정 이유는 ${MEMO_LIMIT}자까지 저장할 수 있어요. 조금 줄여 주세요.`;
        mark('failed', msg);
        if (!silent) onNotify(msg, true);
      } else if (!dirty.current.size) mark('saved');
      if (wrote) await onReload();
      return !dirty.current.size;
    } catch (e: any) {
      if (!mounted.current) return false;
      if (e instanceof ConflictError && e.current?.id === target.id) showConflict(e.current);
      const msg = formatSaveError(e, '지원 결정을 저장하지 못했어요.');
      mark('failed', msg);
      if (!silent) onNotify(msg, true);
      return false;
    }
  };
  const saveRef = useRef(save);
  saveRef.current = save;

  useEffect(
    () =>
      registerSaveGuard(`decision:${target.id}`, {
        isDirty: () => dirty.current.size > 0,
        isFailed: () => statusRef.current === 'failed' && !conflictRef.current,
        isConflicted: () => Boolean(conflictRef.current),
        flushNow: () => saveRef.current(true),
        flushKeepalive: () => {
          const patch = waiting();
          if (!Object.keys(patch).length) return;
          keepalivePut(`/targets/${encodeURIComponent(target.id)}`, { ...patch, expected_updated_at: base.current.updated_at });
        },
        retryFailed: () => saveRef.current(true),
        place: '지원 결정',
      }),
    [target.id],
  );

  const change = (patch: Partial<Mine>) => {
    put({ ...draftRef.current, ...patch });
    (Object.keys(patch) as Field[]).forEach((key) => dirty.current.add(key));
    setTouched(true);
    if (conflictRef.current) return;
    if ('decision_status' in patch) void save(false);
    else {
      mark('saving');
      timer.start(() => void saveRef.current(true), 800);
    }
  };

  const picked = decisionOf(draft.decision_status);
  const count = characterCount(draft.decision_memo);
  const theirs = conflict && read(conflict);

  return (
    <section className="cd-decide" data-ei-tone={picked.tone} aria-labelledby={`${id}-title`}>
      <div className="cd-decide-row">
        <h2 id={`${id}-title`}>내 지원 결정</h2>
        <fieldset
          className="cd-decide-set"
          style={{ '--at': DECISIONS.indexOf(picked) } as CSSProperties}
          aria-labelledby={`${id}-title`}
        >
          <span className="cd-decide-thumb" aria-hidden="true" />
          {DECISIONS.map((d) => (
            <label key={d.id || 'none'} data-ei-tone={d.tone}>
              <input
                type="radio"
                name={`${id}-decision`}
                value={d.id}
                checked={picked.id === d.id}
                onChange={() => change({ decision_status: d.id })}
              />
              <span>{d.label}</span>
            </label>
          ))}
        </fieldset>
        <label className="cd-decide-memo">
          <span className="ei-sr">결정한 이유 한 줄</span>
          <input
            type="text"
            value={draft.decision_memo}
            placeholder="결정한 이유를 한 줄로 남겨 보세요 (선택)"
            aria-invalid={count > MEMO_LIMIT || undefined}
            aria-describedby={count > MEMO_LIMIT - 100 ? `${id}-count` : undefined}
            onChange={(e) => change({ decision_memo: e.target.value })}
            onKeyDown={(e) => {
              if (e.key === 'Enter' && !e.nativeEvent.isComposing) void save(false);
            }}
            onBlur={() => {
              if (dirty.current.size && !conflictRef.current) void save(false);
            }}
          />
        </label>
        <span className="cd-decide-state">
          {touched || status !== 'saved' ? (
            <SaveStatusBadge status={status} errorHint={hint} onRetry={() => void save(false)} />
          ) : (
            <EiBadge tone={picked.tone}>{picked.label}</EiBadge>
          )}
        </span>
      </div>
      {count > MEMO_LIMIT - 100 && (
        <p id={`${id}-count`} className="cd-notes-count" data-over={count > MEMO_LIMIT || undefined}>
          {count} / {MEMO_LIMIT}자{count > MEMO_LIMIT && ' · 넘친 만큼 줄이면 저장돼요'}
        </p>
      )}
      {conflict && theirs && (
        <ConflictBanner
          serverPreview={[decisionOf(theirs.decision_status).label, theirs.decision_memo].filter(Boolean).join(' · ')}
          serverUpdatedAt={conflict.updated_at}
          getMyTextToCopy={() => [decisionOf(draftRef.current.decision_status).label, draftRef.current.decision_memo].filter(Boolean).join(' · ')}
          onLoadServer={async () => {
            const asked = conflictRef.current;
            const seen = draftRef.current;
            const fresh = await api.getTarget(target.id).catch(() => null);
            if (!mounted.current || conflictRef.current !== asked) return;
            if (!fresh) {
              onNotify('저장된 결정을 읽지 못했어요. 잠시 뒤 다시 눌러 주세요.', true);
              return;
            }
            if (draftRef.current !== seen) {
              onNotify('불러오는 사이에 바꾼 것이 있어 그대로 두었어요. 바꾸려면 다시 눌러 주세요.', true);
              return;
            }
            base.current = asBase(fresh);
            dirty.current.clear();
            put(read(fresh));
            showConflict(null);
            mark('saved');
            await onReload();
          }}
          onOverwriteMine={async () => {
            base.current = asBase(conflict);
            showConflict(null);
            await save(false);
          }}
        />
      )}
    </section>
  );
};
