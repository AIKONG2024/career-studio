import { Activity } from './motion/Activity';
import React, { useCallback, useEffect, useRef, useState } from 'react';
import { req } from '../api';
import { holdDataReload, reloadForNewData } from '../utils/dataEpoch';
import { confirmAndFlushBeforeLeave } from '../utils/saveGuard';

interface Item {
  id: string;
  kind: 'backup' | 'before_restore' | 'upload';
  label: string;
  name: string;
  size: number;
  made: string | null;
  sources: number | null;
  targets: number | null;
  error: string | null;
  stamp: string;
}
interface Counts {
  sources: number | null;
  targets: number | null;
  damaged?: boolean;
}
interface ListResp {
  items: Item[];
  more: number;
  current: Counts;
  studio_only: boolean;
}
interface Picked {
  item: Item;
  current: Counts;
  busy: string | null;
}
interface Restored extends Counts {
  files_added: number;
  files_replaced: number;
  left: string[];
  damaged_kept: string | null;
}

const counts = (c: Counts) => `내 경험 ${c.sources ?? '?'} · 지원할 곳 ${c.targets ?? '?'}`;
const sizeText = (n: number) =>
  n >= 1048576 ? `${(n / 1048576).toFixed(1)}MB` : `${Math.max(1, Math.round(n / 1024))}KB`;
const madeText = (iso: string | null) => {
  const d = iso ? new Date(iso) : null;
  if (!d || Number.isNaN(d.getTime())) return '만든 때 모름';
  return d.toLocaleString('ko-KR', {
    year: 'numeric',
    month: 'numeric',
    day: 'numeric',
    hour: '2-digit',
    minute: '2-digit',
    hour12: false,
  });
};

interface Props {
  autoOpen?: boolean;
  /** 자료가 깨져 첫 화면에 바로 보일 때: 가장 새 백업을 골라 검사해 둔다. */
  preselect?: boolean;
  /** 찾은 백업이 없을 때 덧붙이는 말. */
  emptyNote?: string;
}

export const BackupRestorePanel: React.FC<Props> = ({ autoOpen, preselect, emptyNote }) => {
  const [list, setList] = useState<ListResp | null>(null);
  const [picked, setPicked] = useState<Picked | null>(null);
  const [done, setDone] = useState<Restored | null>(null);
  const [busy, setBusy] = useState<'list' | 'inspect' | 'upload' | 'guard' | 'apply' | null>(null);
  const [err, setErr] = useState<string | null>(null);
  const rootRef = useRef<HTMLDivElement>(null);
  const fileRef = useRef<HTMLInputElement>(null);
  const pickedRef = useRef<HTMLDivElement>(null);
  const doneBtnRef = useRef<HTMLButtonElement>(null);

  const inFlight = useRef(false);
  const readBackup = async (item: Item) => {
    setBusy('inspect');
    setPicked(await req<Picked>('POST', '/backup/restore/inspect', { id: item.id }));
  };
  const load = useCallback(async () => {
    if (inFlight.current) return;
    inFlight.current = true;
    setBusy('list');
    setErr(null);
    setPicked(null);
    try {
      const got = await req<ListResp>('GET', '/backup/restore/list');
      setList(got);
      if (preselect) {
        const newest = got.items
          .filter((i) => !i.error && ((i.sources ?? 0) > 0 || (i.targets ?? 0) > 0))
          .sort((a, b) => (b.made || '').localeCompare(a.made || ''))[0];
        if (newest) await readBackup(newest);
      }
    } catch (e: any) {
      setErr(e?.message || '백업을 찾지 못했어요.');
    } finally {
      inFlight.current = false;
      setBusy(null);
    }
  }, [preselect]);

  useEffect(() => {
    if (!autoOpen) return;
    void load();
    if (preselect) return;
    const t = window.setTimeout(() => rootRef.current?.scrollIntoView({ block: 'start' }), 200);
    return () => window.clearTimeout(t);
  }, [autoOpen, preselect, load]);

  useEffect(() => {
    if (preselect) return;
    pickedRef.current?.scrollIntoView({ block: 'nearest' });
  }, [picked, preselect]);

  useEffect(() => {
    if (done) doneBtnRef.current?.focus();
  }, [done]);

  const inspect = async (item: Item) => {
    if (inFlight.current) return;
    inFlight.current = true;
    setErr(null);
    setPicked(null);
    try {
      await readBackup(item);
    } catch (e: any) {
      setErr(e?.message || '백업을 검사하지 못했어요.');
    } finally {
      inFlight.current = false;
      setBusy(null);
    }
  };

  const upload = async (file: File) => {
    if (inFlight.current) return;
    inFlight.current = true;
    setBusy('upload');
    setErr(null);
    setPicked(null);
    try {
      // 파일을 메모리에 읽지 않고 그대로 흘려 보낸다
      const res = await fetch('/api/v3/backup/restore/upload', {
        method: 'POST',
        headers: { 'Content-Type': 'application/octet-stream', 'X-Jaso-Studio': '1' },
        body: file,
      });
      const data = await res.json();
      if (!res.ok) throw new Error(data?.error || '파일을 올리지 못했어요.');
      await readBackup(data.item);
    } catch (e: any) {
      setErr(e?.message || '파일을 올리지 못했어요.');
    } finally {
      inFlight.current = false;
      setBusy(null);
    }
  };

  const apply = async () => {
    if (inFlight.current || !picked) return;
    inFlight.current = true;
    setBusy('guard');
    setErr(null);
    try {
      if (!(await confirmAndFlushBeforeLeave(true))) return;
      setBusy('apply');
      holdDataReload(true);
      const res = await req<{ restored: Restored }>('POST', '/backup/restore/apply', {
        id: picked.item.id,
        stamp: picked.item.stamp,
      });
      setDone(res.restored);
    } catch (e: any) {
      holdDataReload(false);
      setErr(e?.message || '되돌리지 못했어요.');
    } finally {
      inFlight.current = false;
      setBusy(null);
    }
  };

  return (
    <div className="backup-restore" ref={rootRef}>
      <div className="backup-subhead">백업에서 되돌리기</div>
      <p className="backup-hint">
        다른 컴퓨터에서 옮겨 오거나 예전 상태로 돌아갈 때 써요. 되돌리기 전에 지금 자료의 사본을 먼저 만들어요.
      </p>
      <div className="backup-restore-actions">
        <button type="button" className="backup-btn" disabled={Boolean(busy)} aria-busy={busy === 'list'} onClick={() => void load()}>
          {busy === 'list' ? <Activity variant="button" label="백업 찾는 중"/> : '백업 찾아보기'}
        </button>
        <button type="button" className="backup-btn" disabled={Boolean(busy)} aria-busy={busy === 'upload'} onClick={() => fileRef.current?.click()}>
          {busy === 'upload' ? <Activity variant="button" label="백업 파일 읽는 중"/> : '백업 파일 직접 고르기'}
        </button>
        <input
          ref={fileRef}
          type="file"
          accept=".zip"
          hidden
          onChange={(e) => {
            const file = e.target.files?.[0];
            e.target.value = '';
            if (file) void upload(file);
          }}
        />
      </div>

      {list && list.items.length === 0 && (
        <div className="backup-empty" role="status">
          찾은 백업이 없어요. USB나 내려받은 폴더에 있다면 '백업 파일 직접 고르기'를 눌러 주세요.
          {emptyNote ? ` ${emptyNote}` : ''}
        </div>
      )}
      {list && list.items.length > 0 && (
        <ul className="backup-list backup-restore-list" aria-label="찾은 백업">
          {list.items.map((it) => (
            <li key={it.id} className="backup-item">
              <button
                type="button"
                className={`backup-restore-row ${picked?.item.id === it.id ? 'is-picked' : ''}`}
                aria-pressed={picked?.item.id === it.id}
                disabled={Boolean(busy)}
                onClick={() => void inspect(it)}
              >
                <span className="backup-name">
                  {it.kind === 'before_restore' ? '되돌리기 전 자료 · ' : ''}
                  {madeText(it.made)}
                </span>
                <span className="backup-meta">
                  {it.error
                    ? it.error
                    : it.sources === null
                      ? `붙인 파일만 · ${sizeText(it.size)} · ${it.label}`
                      : `${counts(it)} · ${sizeText(it.size)} · ${it.label}`}
                </span>
              </button>
            </li>
          ))}
        </ul>
      )}
      {list && list.more > 0 && (
        <p className="backup-hint">더 오래된 백업 {list.more}개는 '백업 파일 직접 고르기'로 고를 수 있어요.</p>
      )}

      {busy === 'inspect' && (
        <div className="backup-empty" role="status">
          <Activity label="백업 파일 확인 중" live={false}/>
        </div>
      )}

      {picked && (
        <div className="backup-restore-picked" ref={pickedRef} role="status">
          {picked.item.error ? (
            <span>{picked.item.error}</span>
          ) : (
            <>
              <dl className="backup-compare">
                <dt>이 백업</dt>
                <dd>
                  {counts(picked.item)} · {madeText(picked.item.made)}
                </dd>
                <dt>지금</dt>
                <dd>{picked.current.damaged ? '자료 파일이 깨져 있어요' : counts(picked.current)}</dd>
              </dl>
              {picked.current.damaged && (
                <strong>지금 자료 파일이 깨져 있어 사본 대신 그대로 보관해요.</strong>
              )}
              <span className="backup-meta">
                {picked.current.damaged
                  ? "백업이 잘 열려요. 깨진 파일은 내 자료 폴더의 'career_db/깨진 자료'에 그대로 남아요. 백업에 없는 파일은 지우지 않아요."
                  : "백업이 잘 열려요. 되돌리면 지금 자료의 사본이 내 자료 폴더의 'career_db/되돌리기 전'에 남고, 이 목록 맨 위에서 다시 돌아올 수 있어요. 백업에 없는 파일은 지우지 않아요."}
                {list?.studio_only ? ' 이 폴더에서는 스튜디오 자료만 되돌리고 경험 · 작성 폴더는 손대지 않아요.' : ''}
              </span>
              {picked.busy && <span className="backup-meta">{picked.busy}</span>}
              <div className="backup-restore-actions">
                <button type="button" className="backup-btn" disabled={Boolean(busy)} onClick={() => setPicked(null)}>
                  취소
                </button>
                <button
                  type="button"
                  className="backup-btn is-primary"
                  disabled={Boolean(busy)}
                  aria-busy={busy === 'guard' || busy === 'apply'}
                  onClick={() => void apply()}
                >
                  {busy === 'guard' ? <Activity variant="button" label="저장 상태 확인 중"/>
                    : busy === 'apply' ? <Activity variant="button" label="백업에서 복구 중"/> : '이 백업으로 되돌리기'}
                </button>
              </div>
            </>
          )}
        </div>
      )}

      {err && (
        <div className="backup-err" role="alert">
          <span>{err}</span>
        </div>
      )}

      {done && (
        <div className="backup-done-backdrop">
          <div className="backup-done" role="alertdialog" aria-modal="true" aria-labelledby="backup-done-title">
            <strong id="backup-done-title">자료를 되돌렸어요</strong>
            <span>
              {counts(done)}
              {done.files_added + done.files_replaced > 0
                ? ` · 파일 ${done.files_added}개를 넣고 ${done.files_replaced}개를 바꿨어요.`
                : ' · 붙인 파일은 이미 같아서 그대로 뒀어요.'}
            </span>
            {done.left.length > 0 && (
              <span>손대지 않은 것: {done.left.join(' · ')}</span>
            )}
            <span>
              {done.damaged_kept
                ? "깨진 파일은 내 자료 폴더의 'career_db/깨진 자료'에 그대로 남겨 두었어요."
                : "바꾸기 전 자료는 백업 목록 맨 위의 '되돌리기 전 자료'에 있어요."}
            </span>
            <button type="button" ref={doneBtnRef} className="backup-btn is-primary" onClick={reloadForNewData}>
              되돌린 자료 보기
            </button>
          </div>
        </div>
      )}
    </div>
  );
};
