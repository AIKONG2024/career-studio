import { Activity } from './motion/Activity';
import { useEffect, useId, useRef, useState, type FormEvent } from 'react';
import { CircleCheck, KeyRound } from 'lucide-react';
import { req } from '../api';
import './StylePackDownload.css';

type Phase = 'idle' | 'downloading' | 'installing' | 'indexing' | 'ready' | 'error';
type PackStatus = {
  phase: Phase; code: string; elapsed: number; job: number; installed?: boolean;
  /** 함께 설치된 이력서 · 포트폴리오 레퍼런스 수. 예전 서버는 보내지 않는다 */
  doc_resume_count?: number; doc_portfolio_count?: number;
};
const idle: PackStatus = { phase: 'idle', code: '', elapsed: 0, job: 0 };
const stageLabels: Partial<Record<Phase, string>> = {
  downloading: '자료실에서 참고 서재 글을 받고 있어요.',
  installing: '받은 파일을 확인하고 설치하고 있어요.',
  indexing: '참고 서재 목록을 준비하고 있어요.',
};
const errorLabels: Record<string, string> = {
  password: '비밀번호를 입력해 주세요.',
  wrong: '비밀번호가 맞지 않아요. 안내받은 비밀번호를 다시 확인해 주세요.',
  wait: '자료실에서 잠시 후 다시 시도해 달라고 했어요.',
  off: '지금은 자료실을 이용할 수 없어요. 잠시 뒤 다시 시도해 주세요.',
  network: '자료실과 연결하지 못했어요. 연결 상태를 확인하고 다시 시도해 주세요.',
  damaged: '받은 자료가 온전하지 않아요. 다시 다운로드해 주세요.',
  storage: '참고 서재 글을 준비하지 못했어요. 저장 공간과 폴더 권한을 확인하고 다시 시도해 주세요.',
};
const endpoint = '/rlhf/style-pack';
const STAGES: Phase[] = ['downloading', 'installing', 'indexing'];
// 빈 화면이 '이미 끝난 설치'를 처음 보고 목록을 다시 읽게 한 마지막 작업.
// 다시 읽어도 비어 있으면 이 단추가 다시 나타나므로, 같은 작업으로 되풀이해 읽지 않게 기억한다.
let settledJob = 0;

interface Props {
  empty: boolean;
  onInstalled: () => void;
  /** 이미 받은 컴퓨터에서도 단추를 남겨 설치 상태와 받는 방법을 보여 준다 */
  alwaysShow?: boolean;
  variant?: 'default' | 'compact' | 'card';
  /** 아직 받지 않았을 때 단추에 보일 글 */
  label?: string;
}

export function StylePackDownload({
  empty,
  onInstalled,
  alwaysShow = false,
  variant = 'default',
  label = '비밀번호로 참고 글 받기',
}: Props) {
  const uid = useId();
  const titleId = `${uid}-title`;
  const descId = `${uid}-desc`;
  const passwordId = `${uid}-password`;
  const errorId = `${uid}-error`;
  const [status, setStatus] = useState<PackStatus>(idle);
  const [open, setOpen] = useState(false);
  const [submitting, setSubmitting] = useState(false);
  const [connectionError, setConnectionError] = useState(false);
  const [startError, setStartError] = useState(false);
  const [elapsed, setElapsed] = useState(0);
  const [known, setKnown] = useState(false);
  // 이 화면에서 막 끝난 설치. 확인 표시가 한 번 튀어 끝난 것을 알린다
  const [fresh, setFresh] = useState(false);
  const dialog = useRef<HTMLDialogElement>(null);
  const input = useRef<HTMLInputElement>(null);
  const trigger = useRef<HTMLButtonElement>(null);
  const completed = useRef(0);
  const pending = useRef(false);
  const requestVersion = useRef(0);
  const uncertainJob = useRef<number | null>(null);
  const mounted = useRef(false);
  const seen = useRef(false);
  const ranWhileOpen = useRef(false);
  const installedRef = useRef(onInstalled);
  installedRef.current = onInstalled;

  const running = Boolean(stageLabels[status.phase]);
  const busy = submitting || running;
  const installed = Boolean(status.installed) && !empty;
  const finished = !busy && (status.phase === 'ready' || installed);
  const docCounts = [
    Number(status.doc_resume_count) > 0 && `이력서 ${status.doc_resume_count}건`,
    Number(status.doc_portfolio_count) > 0 && `포트폴리오 ${status.doc_portfolio_count}건`,
  ].filter(Boolean).join(' · ');
  const stage = STAGES.indexOf(status.phase);
  // 지난번에 틀린 기록을 다시 열어 볼 때는 흔들지 않고, 방금 틀렸을 때만 흔든다
  const shake = status.phase === 'error' && (status.code === 'wrong' || status.code === 'password') && ranWhileOpen.current;
  const errorText = status.phase === 'error' ? errorLabels[status.code] || errorLabels.network : '';

  // POST 의 답에는 설치 여부가 없어 앞서 확인한 값을 이어 쓴다
  const take = (next: PackStatus) => {
    setStatus((prev) => ({
      ...next,
      installed: next.installed ?? (next.phase === 'ready' || prev.installed),
      doc_resume_count: next.doc_resume_count ?? prev.doc_resume_count,
      doc_portfolio_count: next.doc_portfolio_count ?? prev.doc_portfolio_count,
    }));
    setElapsed(next.elapsed);
    const first = !seen.current;
    seen.current = true;
    if (next.phase !== 'ready' || completed.current === next.job) return;
    completed.current = next.job;
    // 화면을 열기 전에 끝난 설치는 새 소식이 아니다. 목록이 비어 있을 때만 한 번 다시 읽는다
    if (first && (!empty || settledJob === next.job)) return;
    if (first) settledJob = next.job;
    else setFresh(true);
    installedRef.current();
  };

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
        take(next);
        setKnown(true);
        setConnectionError(false);
        if (uncertainJob.current !== null && next.job !== uncertainJob.current) {
          uncertainJob.current = null;
          setStartError(false);
        }
      } catch {
        if (active && !pending.current && version === requestVersion.current) {
          setKnown(true);
          setConnectionError(true);
        }
      } finally {
        if (active) timer = window.setTimeout(poll, empty || open || busy ? 1000 : 4000);
      }
    }
    // 머리말의 단추는 받기 전에만 천천히 살핀다: 다른 자리에서 설치를 마치면 함께 바뀌게
    if (empty || open || busy || (alwaysShow && !status.installed)) void poll();
    return () => {
      active = false;
      mounted.current = false;
      window.clearTimeout(timer);
    };
  }, [empty, open, busy, alwaysShow, status.installed]);

  useEffect(() => {
    if (busy) {
      const timer = window.setInterval(() => setElapsed((value) => value + 1), 1000);
      return () => window.clearInterval(timer);
    }
  }, [busy]);

  useEffect(() => {
    if (!open || !dialog.current) return;
    if (busy) ranWhileOpen.current = true;
    // 이 창에서 지켜본 설치가 끝났을 때만 스스로 닫는다. 설치 상태를 보러 연 창은 그대로 둔다
    if (status.phase === 'ready' && ranWhileOpen.current && !busy) {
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
      seen.current = true;
      take(next);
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

  const show = () => {
    ranWhileOpen.current = false;
    setOpen(true);
  };

  if (!alwaysShow && !empty && !busy && !open && status.phase !== 'error') return null;
  // 조건이 좁아 목록만 빈 것인지, 받은 글이 없는 것인지 알기 전에는 받기를 권하지 않는다
  if (variant === 'card' && !busy && !open && (!known || status.installed)) return null;

  const Icon = installed ? CircleCheck : KeyRound;
  const buttonText = busy ? '참고 글 받는 중 · 상태 보기' : installed ? '참고 글 자료 받기 · 설치됨' : label;

  return (
    <div className={`style-pack-entry is-${variant}`}>
      {variant === 'card' && (
        <>
          <strong className="style-pack-card-title">참고 글을 아직 받지 않았어요</strong>
          <p className="style-pack-card-copy">자료를 공유한 분에게 따로 받은 비밀번호로 합격 자소서를 이 컴퓨터에 설치할 수 있어요.</p>
        </>
      )}
      <button
        ref={trigger}
        type="button"
        className={`style-pack-open${installed && !busy ? ' is-installed' : ''}${fresh && !busy ? ' is-fresh' : ''}`}
        aria-haspopup="dialog"
        onClick={show}
      >
        {busy ? <Activity variant="icon" label=""/> : <Icon size={15} aria-hidden="true" />}
        {buttonText}
      </button>
      {busy && variant !== 'compact' && (
        <span className="style-pack-entry-status">
          <span role="status">{stageLabels[status.phase] || '다운로드를 시작하고 있어요.'}</span>
          <span>{elapsed}초 경과</span>
        </span>
      )}
      {!open && !installed && errorText && <span className="style-pack-error" role="alert">{errorText}</span>}
      <dialog
        ref={dialog}
        className="style-pack-dialog"
        aria-labelledby={titleId}
        aria-describedby={descId}
        onCancel={(event) => { event.preventDefault(); event.stopPropagation(); close(); }}
        onClose={() => setOpen(false)}
        onKeyDown={(event) => event.stopPropagation()}
      >
        <form onSubmit={download}>
          <h2 id={titleId}>합격 자소서 받기</h2>
          <p id={descId}>
            {finished
              ? '이 컴퓨터에는 참고 서재의 합격 글이 이미 설치돼 있어요. 다시 받지 않아도 바로 읽을 수 있어요.'
              : '자료를 공유한 분에게 따로 받은 자료실 비밀번호를 입력하세요. Google이나 GitHub 계정 비밀번호를 입력하지 마세요.'}
          </p>
          {busy ? (
            <div className="style-pack-progress">
              <div className="style-pack-bar" role="progressbar" aria-label="참고 서재 글 준비 진행 중"><i /></div>
              <strong role="status"><Activity live={false} label={stageLabels[status.phase] || '다운로드를 시작하고 있어요.'}/></strong>
              <ol className="style-pack-stages" aria-hidden="true">
                {['받기', '설치', '목록 준비'].map((name, i) => (
                  <li key={name} className={i < stage ? 'is-done' : i === Math.max(stage, 0) ? 'is-now' : undefined}>{name}</li>
                ))}
              </ol>
              <span>{elapsed}초 경과 · 처음에는 몇 분 걸릴 수 있어요.</span>
              <span>창을 닫거나 다른 화면으로 이동해도 설치는 계속돼요.</span>
            </div>
          ) : finished ? (
            <div className="style-pack-guide">
              <strong role="status"><CircleCheck size={16} aria-hidden="true" />참고 글 설치됨</strong>
              {docCounts && <p>자소서와 함께 {docCounts}도 준비됐어요.</p>}
              <p>다른 컴퓨터에서 처음 받을 때는 이렇게 해요.</p>
              <ol>
                <li>자료를 관리하는 사람에게 비밀번호를 말로 전해 받아요.</li>
                <li>그 컴퓨터의 참고 서재에서 ‘비밀번호로 참고 글 받기’를 눌러요.</li>
                <li>비밀번호를 입력하면 내려받기와 설치가 이어서 끝나요.</li>
              </ol>
            </div>
          ) : (
            <div className={`style-pack-password${shake ? ' is-wrong' : ''}`}>
              <label htmlFor={passwordId}>자료실 비밀번호</label>
              <input
                ref={input}
                id={passwordId}
                className="input"
                type="password"
                autoComplete="new-password"
                required
                maxLength={64}
                aria-invalid={status.code === 'wrong' || status.code === 'password'}
                aria-describedby={errorText ? `${descId} ${errorId}` : descId}
              />
              {errorText && <span id={errorId} className="style-pack-error" role="alert">{errorText}</span>}
              <p>다운로드를 누르면 자료실에 비밀번호와 요청 형식 번호만 보내요. 스튜디오에 비밀번호를 저장하지 않아요. 설치가 끝나면 참고 서재에서 바로 읽을 수 있어요.</p>
            </div>
          )}
          {!busy && <p>개인 학습용 자료예요. 자료와 비밀번호를 다른 사람에게 전달하지 마세요.</p>}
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
              {busy ? '닫기 (설치 계속)' : finished ? '닫기' : '취소'}
            </button>
            {!busy && !finished && (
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
