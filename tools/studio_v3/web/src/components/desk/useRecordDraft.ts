import { useCallback, useEffect, useRef, useState } from 'react';
import { api, ConflictError, enc, keepalivePut } from '../../api';
import type { OutputItem } from '../../types';
import { AUTOSAVE_PAUSE_MS, PauseTimer } from '../../utils/autosave';
import { enqueueRecordSave, formatSaveError, registerSaveGuard, type SaveStatus } from '../../utils/saveGuard';
import { sanitizeRecordContent, type RecordContent } from '../records/recordPure';

// 편집 중인 사본과 마지막 저장본을 따로 기억한다. 응답이 늦게 와도 뒤에 친 글은 사라지지 않는다.
export function useRecordDraft(output: OutputItem) {
  const id = output.id;
  const key = 'record:' + id;
  const [value, setValue] = useState(() => sanitizeRecordContent(output.content));
  const [saved, setSaved] = useState(output);
  const [status, setStatus] = useState<SaveStatus>('saved');
  const [error, setError] = useState('');
  const [conflict, showConflict] = useState<OutputItem | null>(null);
  const latest = useRef(value);
  const original = useRef(output);
  const pending = useRef(false);
  const failed = useRef(false);
  const other = useRef<OutputItem | null>(null);
  const timer = useRef(new PauseTimer());
  const apply = useCallback((record: OutputItem) => {
    if (record.id !== id) return;
    timer.current.stop();
    original.current = record;
    latest.current = sanitizeRecordContent(record.content);
    pending.current = failed.current = false;
    other.current = null;
    setSaved(record);
    setValue(latest.current);
    setStatus('saved');
    setError('');
    showConflict(null);
  }, [id]);

  useEffect(() => {
    if (output.updated_at <= original.current.updated_at || pending.current) return;
    apply(output);
  }, [output, apply]);

  const flush = useCallback(() => enqueueRecordSave(key, async () => {
    timer.current.stop();
    if (other.current) return false;
    while (pending.current) {
      const writing = latest.current;
      setStatus('saving');
      try {
        const result = await api.updateOutput(id, { content: writing, expected_updated_at: original.current.updated_at });
        original.current = result;
        setSaved(result);
        failed.current = false;
        setError('');
        if (writing === latest.current) {
          pending.current = false;
          setStatus('saved');
        }
      } catch (e) {
        if (e instanceof ConflictError && e.current?.id === id) {
          other.current = e.current;
          showConflict(e.current);
        }
        failed.current = true;
        setError(formatSaveError(e));
        setStatus('failed');
        return false;
      }
    }
    return true;
  }), [key, id]);
  const change = (next: RecordContent) => {
    latest.current = next;
    pending.current = true;
    setValue(next);
    if (other.current) return;
    setStatus('saving');
    timer.current.start(() => { void flush(); }, AUTOSAVE_PAUSE_MS);
  };
  useEffect(() => {
    const alarm = timer.current;
    const release = registerSaveGuard(key, {
      isDirty: () => pending.current,
      isFailed: () => failed.current,
      isConflicted: () => !!other.current,
      flushNow: flush, retryFailed: flush,
      flushKeepalive: () => keepalivePut('/outputs/' + enc(id), {
        content: latest.current, expected_updated_at: original.current.updated_at,
      }),
    });
    return () => { alarm.stop(); release(); };
  }, [flush, id, key]);
  const overwrite = async () => {
    if (!other.current) return;
    original.current = other.current;
    other.current = null;
    showConflict(null);
    await flush();
  };
  return { value, saved, key, change, apply, status, error, conflict, overwrite, flush,
    current: () => latest.current, version: () => original.current.updated_at };
}
