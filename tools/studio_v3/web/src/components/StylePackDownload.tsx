import { useEffect, useRef, useState, type FormEvent } from 'react';
import { Download } from 'lucide-react';
import { req } from '../api';
import './StylePackDownload.css';

type Phase = 'idle' | 'downloading' | 'installing' | 'indexing' | 'ready' | 'error';
type PackStatus = { phase: Phase; code: string; elapsed: number; job: number };
const idle: PackStatus = { phase: 'idle', code: '', elapsed: 0, job: 0 };
const stageLabels: Partial<Record<Phase, string>> = {
  downloading: '자료실에서 문체 예시를 받고 있어요.',
  installing: '받은 파일을 확인하고 설치하고 있어요.',
  indexing: '문체 예시 목록을 준비하고 있어요.',
};
const errorLabels: Record<string, string> = {
  password: '자료 비밀번호를 입력해 주세요.',
  wrong: '자료 비밀번호가 맞지 않아요. 다시 확인해 주세요.',
  wait: '자료실에서 잠시 후 다시 시도해 달라고 했어요.',
  off: '지금은 자료실을 이용할 수 없어요. 잠시 뒤 다시 시도해 주세요.',
  network: '자료실과 연결하지 못했어요. 연결 상태를 확인하고 다시 시도해 주세요.',
  damaged: '받은 자료가 온전하지 않아요. 다시 다운로드해 주세요.',
  storage: '문체 예시를 준비하지 못했어요. 저장 공간과 폴더 권한을 확인하고 다시 시도해 주세요.',
};
const endpoint = '/rlhf/style-pack';

interface Props {
  empty: boolean;
  onInstalled: () => void;
}

export function StylePackDownload({ empty, onInstalled }: Props) {
  const [status, setStatus] = useState<PackStatus>(idle);
  const [open, setOpen] = useState(false);
  const [submitting, setSubmitting] = useState(false);
  const [connectionError, setConnectionError] = useState(false);
  const [startError, setStartError] = useState(false);
  const [elapsed, setElapsed] = useState(0);
  const dialog = useRef<HTMLDialogElement>(null);
  const input = useRef<HTMLInputElement>(null);
  const trigger = useRef<HTMLButtonElement>(null);
  const completed = useRef(0);
  const pending = useRef(false);
  const requestVersion = useRef(0);
  const uncertainJob = useRef<number | null>(null);
  const mounted = useRef(false);
  const installedRef = useRef(onInstalled);
  installedRef.current = onInstalled;

  const running = Boolean(stageLabels[status.phase]);
  const busy = submitting || running;
  const errorText = status.phase === 'error' ? errorLabels[status.code] || errorLabels.network : '';

  // 작업은 서버에서 계속되므로 도구를 벗어났다가 돌아와도 같은 단계를 표시한다.
  useEffect(() => {
    let active = true;
    let timer: number | undefined;
    mounted.current = true;
    async function poll() {
      const version = requestVersion.current;
      try {
        const next = await req<PackStatus>('GET', endpoint);
        if (!active || pending.current || version !== requestVersion.current) return;
        setStatus(next);
        setElapsed(next.elapsed);
        setConnectionError(false);
        if (uncertainJob.current !== null && next.job !== uncertainJob.current) {
          uncertainJob.current = null;
          setStartError(false);
        }
        if (next.phase === 'ready' && completed.current !== next.job) {
          completed.current = next.job;
          installedRef.current();
        }
      } catch {
        if (active && !pending.current && version === requestVersion.current) setConnectionError(true);
      } finally {
        if (active) timer = window.setTimeout(poll, 1000);
      }
    }
    if (empty || open || busy) void poll();
    return () => {
      active = false;
      mounted.current = false;
      window.clearTimeout(timer);
    };
  }, [empty, open, busy]);

  useEffect(() => {
    if (busy) {
      const timer = window.setInterval(() => setElapsed((value) => value + 1), 1000);
      return () => window.clearInterval(timer);
    }
  }, [busy]);

  useEffect(() => {
    if (!open || !dialog.current) return;
    if (status.phase === 'ready' && !busy) {
      dialog.current.close();
      setOpen(false);
      return;
    }
    if (!dialog.current.open) dialog.current.showModal();
    if (!busy) input.current?.focus();
  }, [open, busy, status.phase]);

  const close = () => {
    if (input.current) input.current.value = '';
    dialog.current?.close();
    setOpen(false);
    if (trigger.current?.isConnected) trigger.current.focus();
  };

  async function download(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (busy || pending.current || !input.current) return;
    const password = input.current.value;
    input.current.value = '';
    pending.current = true;
    requestVersion.current += 1;
    uncertainJob.current = null;
    setStartError(false);
    setSubmitting(true);
    setConnectionError(false);
    setElapsed(0);
    try {
      const next = await req<PackStatus>('POST', endpoint, { password });
      if (!mounted.current) return;
      setStatus(next);
      setElapsed(next.elapsed);
      if (next.phase === 'ready' && completed.current !== next.job) {
        completed.current = next.job;
        installedRef.current();
      }
    } catch {
      // 요청 결과가 불확실해도 상태 확인을 계속한다.
      if (mounted.current) {
        uncertainJob.current = status.job;
        setStartError(true);
        setConnectionError(true);
      }
    } finally {
      pending.current = false;
      if (mounted.current) setSubmitting(false);
    }
  }

  if (!empty && !busy && !open && status.phase !== 'error') return null;

  return (
    <div className="style-pack-entry">
      <button
        ref={trigger}
        type="button"
        className="btn accent style-pack-open"
        onClick={() => setOpen(true)}
      >
        <Download size={15} aria-hidden="true" />
        {busy ? '문체 예시 받는 중 · 상태 보기' : '문체 예시 받기'}
      </button>
      {busy && (
        <span className="style-pack-entry-status">
          <span role="status">{stageLabels[status.phase] || '다운로드를 시작하고 있어요.'}</span>
          <span>{elapsed}초 경과</span>
        </span>
      )}
      {!open && errorText && <span className="style-pack-error" role="alert">{errorText}</span>}
      <dialog
        ref={dialog}
        className="style-pack-dialog"
        aria-labelledby="style-pack-title"
        aria-describedby="style-pack-description"
        onCancel={(event) => { event.preventDefault(); close(); }}
        onClose={() => setOpen(false)}
        onKeyDown={(event) => event.stopPropagation()}
      >
        <form onSubmit={download}>
          <h2 id="style-pack-title">문체 예시 받기</h2>
          <p id="style-pack-description">
            다운로드를 누르면 승인된 기존 자료실에 자료 비밀번호만 전송해요.
            문체 예시는 이 컴퓨터에 자동으로 설치되고 바로 목록에 나타나요.
          </p>
          {busy ? (
            <div className="style-pack-progress">
              <progress aria-label="문체 예시 준비 진행 중" />
              <strong role="status">{stageLabels[status.phase] || '다운로드를 시작하고 있어요.'}</strong>
              <span>{elapsed}초 경과 · 처음에는 몇 분 걸릴 수 있어요.</span>
              <span>창을 닫거나 다른 도구로 이동해도 설치는 계속돼요.</span>
            </div>
          ) : status.phase === 'ready' ? (
            <strong role="status">문체 예시 준비를 마쳤어요. 목록에서 글을 골라 보세요.</strong>
          ) : (
            <div className="style-pack-password">
              <label htmlFor="style-pack-password">자료 비밀번호</label>
              <input
                ref={input}
                id="style-pack-password"
                className="input"
                type="password"
                autoComplete="new-password"
                required
                maxLength={64}
                aria-invalid={status.code === 'wrong' || status.code === 'password'}
                aria-describedby={errorText ? 'style-pack-password-error' : undefined}
              />
              {errorText && <span id="style-pack-password-error" className="style-pack-error" role="alert">{errorText}</span>}
            </div>
          )}
          {startError && !busy && (
            <p className="style-pack-error" role="alert">
              다운로드 시작을 확인하지 못했어요. 서버와 연결되면 상태를 확인하고 다시 시도해 주세요.
            </p>
          )}
          {connectionError && (
            <p className="style-pack-error" role="alert">
              스튜디오 서버와 상태를 확인하지 못했어요. 연결되면 다시 확인해요.
            </p>
          )}
          <div className="style-pack-actions">
            <button type="button" className="btn" onClick={close}>
              {busy ? '닫기 (설치 계속)' : status.phase === 'ready' ? '닫기' : '취소'}
            </button>
            {!busy && status.phase !== 'ready' && (
              <button type="submit" className="btn solid">
                {status.phase === 'error' ? '다시 다운로드' : '다운로드'}
              </button>
            )}
          </div>
        </form>
      </dialog>
    </div>
  );
}
