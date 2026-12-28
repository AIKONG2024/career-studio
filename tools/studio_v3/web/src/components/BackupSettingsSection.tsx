import { Activity } from './motion/Activity';
import React, { useCallback, useEffect, useRef, useState } from 'react';
import {
  AlertTriangle,
  CheckCircle2,
  FolderPlus,
  HardDrive,
  Info,
  Play,
  RefreshCw,
  Trash2,
} from 'lucide-react';
import { req } from '../api';
import { BackupRestorePanel } from './BackupRestorePanel';
import './BackupSettingsSection.css';

interface BackupPlace {
  place: string;
  label: string;
  folder_name: string;
  exists: boolean;
  count: number;
  newest_name: string | null;
}

interface BackupCandidate {
  label: string;
  path: string;
  kind: string;
  already_added: boolean;
}

interface BackupLastResult {
  place: string;
  label: string;
  ok: boolean;
  skipped: boolean;
  file_name: string | null;
  size: number;
  error: string | null;
  at: string | null;
}

interface BackupLast {
  at: string | null;
  files: number;
  size: number;
  all_ok: boolean;
  results: BackupLastResult[];
}

interface BackupStatusResp {
  practice: boolean;
  paused?: string | null;
  running: boolean;
  every_hours: number;
  due: boolean;
  places: BackupPlace[];
  candidates: BackupCandidate[];
  last: BackupLast | null;
}

interface Props {
  open: boolean;
  onNotify: (msg: string, isErr?: boolean) => void;
  openRestore?: boolean;
  /** 내 자료 폴더가 동기화 폴더 안이면 그 이름. 확실하지 않으면 비어 있다. */
  sync?: string | null;
}

function formatBytes(n: number): string {
  if (!n || n <= 0) return '0KB';
  if (n >= 1048576) return `${(n / 1048576).toFixed(1)}MB`;
  return `${Math.max(1, Math.round(n / 1024))}KB`;
}

function formatTime(iso: string | null): string {
  if (!iso) return '';
  try {
    const d = new Date(iso);
    if (Number.isNaN(d.getTime())) return iso;
    return d.toLocaleString('ko-KR', {
      month: 'numeric',
      day: 'numeric',
      hour: '2-digit',
      minute: '2-digit',
      hour12: false,
    });
  } catch {
    return iso;
  }
}

export const BackupSettingsSection: React.FC<Props> = ({ open, onNotify, openRestore, sync }) => {
  const [status, setStatus] = useState<BackupStatusResp | null>(null);
  const inFlight = useRef(false);
  const [loading, setLoading] = useState(false);
  const [err, setErr] = useState<string | null>(null);
  const [busy, setBusy] = useState<string | null>(null);
  const [customPath, setCustomPath] = useState('');
  const [formErr, setFormErr] = useState<string | null>(null);
  const [confirmRemove, setConfirmRemove] = useState<string | null>(null);

  const load = useCallback(async () => {
    if (inFlight.current) return;
    inFlight.current = true;
    setLoading(true);
    setErr(null);
    try {
      const data = await req<BackupStatusResp>('GET', '/backup/status');
      setStatus(data);
    } catch (e: any) {
      setErr(e?.message || '백업 상태를 불러오지 못했어요.');
    } finally {
      inFlight.current = false;
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    if (open) {
      setFormErr(null);
      setConfirmRemove(null);
      void load();
    }
  }, [open, load]);

  const addPlace = async (pathToAdd: string, label?: string) => {
    const trimmed = pathToAdd.trim();
    if (!trimmed) {
      setFormErr('백업할 폴더 경로를 입력해 주세요.');
      return;
    }
    if (inFlight.current) return;
    inFlight.current = true;
    setBusy(`add:${trimmed}`);
    setFormErr(null);
    try {
      const next = await req<BackupStatusResp>('POST', '/backup/places', { path: trimmed });
      setStatus(next);
      setCustomPath('');
      onNotify(`'${label || trimmed}' 자리를 백업 목록에 더했어요.`);
    } catch (e: any) {
      const msg = e?.message || '백업 자리를 더하지 못했어요.';
      setFormErr(msg);
      onNotify(msg, true);
    } finally {
      inFlight.current = false;
      setBusy(null);
    }
  };

  const removePlace = async (place: BackupPlace) => {
    if (inFlight.current) return;
    inFlight.current = true;
    setBusy(`rm:${place.place}`);
    setFormErr(null);
    try {
      const next = await req<BackupStatusResp>('POST', '/backup/places/remove', { path: place.place });
      setStatus(next);
      setConfirmRemove(null);
      onNotify(`'${place.label}' 자리를 목록에서 뺐어요. 이미 만든 백업 파일은 그대로 남아요.`);
    } catch (e: any) {
      const msg = e?.message || '백업 자리를 빼지 못했어요.';
      setFormErr(msg);
      onNotify(msg, true);
    } finally {
      inFlight.current = false;
      setBusy(null);
    }
  };

  const runBackupNow = async () => {
    if (inFlight.current || !status || status.places.length === 0) return;
    inFlight.current = true;
    setBusy('run');
    setFormErr(null);
    try {
      const res = await req<{ result: { skipped: boolean; all_ok: boolean; files: number }; status: BackupStatusResp }>(
        'POST',
        '/backup/run',
        { force: false }
      );
      setStatus(res.status);
      if (res.result.skipped) {
        onNotify('지난 백업과 내용이 같아서 새 파일을 만들지 않았어요.');
      } else if (res.result.all_ok) {
        onNotify(`백업을 마쳤어요(파일 ${res.result.files}개 확인 완료).`);
      } else {
        onNotify('일부 백업 자리에 저장하지 못했어요. 아래 상태를 확인해 주세요.', true);
      }
    } catch (e: any) {
      const msg = e?.message || '백업을 실행하지 못했어요.';
      setFormErr(msg);
      onNotify(msg, true);
    } finally {
      inFlight.current = false;
      setBusy(null);
    }
  };

  const places = status?.places || [];
  const availableCandidates = (status?.candidates || []).filter((c) => !c.already_added);
  const everyHours = status?.every_hours || 24;

  return (
    <section className="backup-sec" aria-label="내 자료 자동 백업">
      <div className="backup-head">
        <div className="backup-title">
          <HardDrive size={14} style={{ color: 'var(--accent)' }} aria-hidden="true" />
          <span>내 자료 자동 백업 ({places.length})</span>
        </div>
        <div className="backup-head-actions">
          <button
            type="button"
            className="backup-btn"
            disabled={loading || Boolean(busy)}
            aria-busy={loading}
            onClick={() => void load()}
          >
            {loading && status ? <Activity variant="button" label="백업 상태 읽는 중"/>
              : <><RefreshCw size={12} aria-hidden="true" /><span>새로고침</span></>}
          </button>
          <button
            type="button"
            className="backup-btn is-primary"
            disabled={loading || Boolean(busy) || places.length === 0}
            aria-busy={busy === 'run'}
            onClick={() => void runBackupNow()}
          >
            {busy === 'run' ? <Activity variant="button" label="백업 파일 만드는 중"/>
              : <><Play size={12} aria-hidden="true" /><span>지금 백업</span></>}
          </button>
        </div>
      </div>

      <p className="backup-hint">
        자동 백업은 프로그램이 켜져 있는 동안 {everyHours}시간마다 내 경험 · 서류 · 설정을 zip 파일로 저장해요. 남의 합격 글과 기업 조사 원문은 담지 않아요.
      </p>

      {sync && (
        <p className="backup-hint">
          내 자료 폴더가 {sync} 동기화 폴더 안에 있어요. 켜 둔 채 동기화되면 자료가 깨질 수 있으니, 백업 자리를 따로 정해 두세요.
        </p>
      )}

      {status?.paused && (
        <div className="backup-note" role="status">
          <Info size={14} style={{ flexShrink: 0, marginTop: 2 }} aria-hidden="true" />
          <span>{status.paused}</span>
        </div>
      )}

      {status?.practice && (
        <div className="backup-note" role="status">
          <Info size={14} style={{ flexShrink: 0, marginTop: 2 }} aria-hidden="true" />
          <span>연습 폴더에서는 자동 백업이 돌지 않아요. 백업 자리를 정해 두면 실제 내 자료 폴더에서 쓰여요.</span>
        </div>
      )}

      {loading && !status ? (
        <div className="backup-empty"><Activity label="백업 상태 읽는 중"/></div>
      ) : err ? (
        <div className="backup-err" role="alert">
          <span>{err}</span>
          <button type="button" className="backup-btn" onClick={() => void load()}>
            다시 불러오기
          </button>
        </div>
      ) : (
        <>
          {places.length === 0 ? (
            <div className="backup-empty" role="status">
              {availableCandidates.length > 0
                ? '아직 백업할 곳을 정하지 않았어요. 아래에서 찾은 폴더를 고르거나 직접 폴더 경로를 넣어 주세요.'
                : '백업할 곳을 골라 주세요. 구글 드라이브 같은 동기화 폴더나 이 컴퓨터의 다른 폴더 경로를 아래에 입력해 추가할 수 있어요.'}
            </div>
          ) : (
            <ul className="backup-list">
              {places.map((p) => {
                const isConfirming = confirmRemove === p.place;
                return (
                  <li key={p.place} className="backup-item">
                    <div className="backup-item-row">
                      <div className="backup-item-info">
                        <div className="backup-item-top">
                          <span className="backup-name">{p.label}</span>
                          <span className={p.exists ? 'backup-badge is-ok' : 'backup-badge is-bad'}>
                            {p.exists ? (
                              <>
                                <CheckCircle2 size={12} aria-hidden="true" />
                                <span>연결됨</span>
                              </>
                            ) : (
                              <>
                                <AlertTriangle size={12} aria-hidden="true" />
                                <span>폴더 없음</span>
                              </>
                            )}
                          </span>
                        </div>
                        <span className="backup-path">{p.place}</span>
                        <span className="backup-meta">
                          하위 폴더: {p.folder_name} · 백업 {p.count}개
                          {p.newest_name ? ` · 최근 ${p.newest_name}` : ''}
                        </span>
                      </div>
                      <button
                        type="button"
                        className="backup-btn is-danger"
                        disabled={Boolean(busy)}
                        onClick={() => setConfirmRemove(isConfirming ? null : p.place)}
                      >
                        <Trash2 size={12} aria-hidden="true" />
                        <span>자리 빼기</span>
                      </button>
                    </div>
                    {isConfirming && (
                      <div className="backup-confirm" role="alert">
                        <span>
                          이 자리를 백업 목록에서 뺄까요? 이미 만들어 둔 백업 zip 파일은 지워지지 않고 그대로 남아요.
                        </span>
                        <div className="backup-confirm-actions">
                          <button
                            type="button"
                            className="backup-btn"
                            disabled={Boolean(busy)}
                            onClick={() => setConfirmRemove(null)}
                          >
                            취소
                          </button>
                          <button
                            type="button"
                            className="backup-btn is-danger-solid"
                            disabled={Boolean(busy)}
                            aria-busy={busy === `rm:${p.place}`}
                            onClick={() => void removePlace(p)}
                          >
                            {busy === `rm:${p.place}` ? <Activity variant="button" label="백업 자리 빼는 중"/> : '빼기 확인'}
                          </button>
                        </div>
                      </div>
                    )}
                  </li>
                );
              })}
            </ul>
          )}

          {availableCandidates.length > 0 && (
            <div className="backup-cands">
              <div className="backup-subhead">이 컴퓨터에서 찾은 동기화 폴더</div>
              <ul className="backup-list">
                {availableCandidates.map((c) => (
                  <li key={c.path} className="backup-item">
                    <div className="backup-item-row">
                      <div className="backup-item-info">
                        <span className="backup-name">{c.label}</span>
                        <span className="backup-path">{c.path}</span>
                      </div>
                      <button
                        type="button"
                        className="backup-btn"
                        disabled={Boolean(busy)}
                        aria-busy={busy === `add:${c.path}`}
                        onClick={() => void addPlace(c.path, c.label)}
                      >
                        {busy === `add:${c.path}` ? <Activity variant="button" label="백업 자리 추가 중"/>
                          : <><FolderPlus size={12} aria-hidden="true" /><span>이 곳으로 추가</span></>}
                      </button>
                    </div>
                  </li>
                ))}
              </ul>
            </div>
          )}

          <div className="backup-add-form">
            <label htmlFor="backup-place-path-input" className="backup-subhead">
              백업할 폴더 직접 추가
            </label>
            <div className="backup-add-row">
              <input
                id="backup-place-path-input"
                type="text"
                className="input backup-add-input"
                value={customPath}
                onChange={(e) => {
                  setCustomPath(e.target.value);
                  if (formErr) setFormErr(null);
                }}
                onKeyDown={(e) => {
                  if (e.key === 'Enter' && !busy) {
                    e.preventDefault();
                    void addPlace(customPath);
                  }
                }}
                placeholder="예: ~/Documents/내백업 또는 D:\백업"
              />
              <button
                type="button"
                className="backup-btn"
                aria-busy={busy === `add:${customPath.trim()}`}
                disabled={Boolean(busy) || !customPath.trim()}
                onClick={() => void addPlace(customPath)}
              >
                <FolderPlus size={12} aria-hidden="true" />
                <span>{busy === `add:${customPath.trim()}` ? <Activity variant="button" label="백업 자리 추가 중"/> : '자리 추가'}</span>
              </button>
            </div>
            {formErr && (
              <div className="backup-err" role="alert">
                <span>{formErr}</span>
              </div>
            )}
          </div>

          {status?.last && (
            <div className="backup-last" role="status">
              <div className="backup-last-row">
                {status.last.all_ok ? (
                  <CheckCircle2 size={14} style={{ color: 'var(--ok)', flexShrink: 0 }} aria-hidden="true" />
                ) : (
                  <AlertTriangle size={14} style={{ color: 'var(--bad)', flexShrink: 0 }} aria-hidden="true" />
                )}
                <strong>
                  마지막 백업: {formatTime(status.last.at)} · {status.last.all_ok ? '정상 완료' : '일부 실패'}
                </strong>
                <span>
                  (파일 {status.last.files}개 · {formatBytes(status.last.size)})
                </span>
              </div>
              {status.last.results
                .filter((r) => !r.ok && r.error)
                .map((r) => (
                  <span key={r.place} className="backup-meta" style={{ color: 'var(--bad)' }}>
                    {r.label}: {r.error}
                  </span>
                ))}
            </div>
          )}
        </>
      )}

      {open && <BackupRestorePanel autoOpen={openRestore} />}
    </section>
  );
};
