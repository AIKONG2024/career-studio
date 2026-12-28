import { Activity } from './motion/Activity';
import { useEffect, useRef, useState } from 'react';
import { ArrowDownToLine, RefreshCw } from 'lucide-react';
import { req } from '../api';
import { anyConflicted, anyDirty, anyFailed, anyProposalEdit, anyStreaming, unsentPlace } from '../utils/saveGuard';
import './StudioUpdate.css';

interface Update {
  version: string;
  enabled: boolean;
  auto?: boolean;
  busy?: boolean;
  latest?: string;
  available?: boolean;
  pending?: string;
  digest?: string;
  failed?: string;
  instance?: string;
  restart?: boolean;
  reason?: string;
  notes?: string;
}

function browserTabId(): string {
  return Array.from(crypto.getRandomValues(new Uint8Array(16)), n => n.toString(16).padStart(2, '0')).join('');
}

export function restartBlocker(): string {
  if (anyConflicted()) return '다른 창과 겹친 글을 먼저 정리해 주세요.';
  if (anyFailed()) return '저장에 실패한 글을 먼저 저장해 주세요.';
  if (document.querySelector('[data-save-status="saving"], [data-save-status="failed"]')) return '저장이 끝났는지 먼저 확인해 주세요.';
  const place = unsentPlace();
  if (place && !anyProposalEdit()) return `${place}에 보내지 않은 글이 있어요. 더하거나 지운 뒤 다시 눌러 주세요.`;
  if (anyDirty() || anyProposalEdit()) return '저장하지 않은 글이나 수정 중인 초안을 먼저 저장해 주세요.';
  if (anyStreaming()) return 'AI 작업이 끝날 때까지 기다려 주세요.';
  if (document.querySelector('[role="dialog"], [role="alertdialog"]')) return '열린 작업 창을 먼저 마무리해 주세요.';
  if (document.querySelector('.v3-main .spin, .v3-main [aria-busy="true"]')) return '진행 중인 작업이 끝날 때까지 기다려 주세요.';
  const drafts = document.querySelectorAll<HTMLInputElement | HTMLTextAreaElement>(
    '.chat-composer textarea, #target-url-input, [id^="target-manual-"], #fix4a-source-tag-input, #resume-new-skill-input, input[aria-label="추가 이유 한 줄"]'
  );
  if (Array.from(drafts).some(input => input.value.trim())) return '아직 제출하지 않은 입력 내용이 있어요.';
  return '';
}

type UpdateAction = 'check' | 'install' | 'preference' | 'apply';
const actionLabel: Record<UpdateAction, string> = {
  check: '새 버전 확인 중',
  install: '업데이트 받는 중',
  preference: '업데이트 설정 저장 중',
  apply: '업데이트 적용 요청 중',
};

const pause = (ms: number) => new Promise<void>(resolve => window.setTimeout(resolve, ms));

export function useStudioUpdate(blocker: () => string) {
  const [info, setInfo] = useState<Update>();
  const [actionPending, setActionPending] = useState<UpdateAction>();
  const busy = Boolean(actionPending);
  const [error, setError] = useState('');
  const [notice, setNotice] = useState('');
  const [restarting, setRestarting] = useState(false);
  const tab = useRef('');
  const operation = useRef(false);
  const revision = useRef(0);
  const latestBlocker = useRef(blocker);
  latestBlocker.current = blocker;

  useEffect(() => {
    if (!tab.current) tab.current = browserTabId();
    let alive = true;
    let enabled = true;
    let polling = false;
    const poll = async () => {
      if (!enabled || operation.current || polling) return;
      polling = true;
      const before = revision.current;
      try {
        // 이전 실행에서 살아 있던 탭도 새 서버에서 다시 등록한다.
        const next = await req<Update>('POST', '/updates/session', { tab: tab.current });
        enabled = next.enabled;
        if (alive && before === revision.current && !operation.current) setInfo(next);
      } catch {
        // 자동 확인과 상태 조회에 실패해도 기존 화면은 계속 쓸 수 있다.
      } finally {
        polling = false;
      }
    };
    void poll();
    const timer = window.setInterval(() => void poll(), 3000);
    return () => { alive = false; window.clearInterval(timer); };
  }, []);

  async function restart(next: Update) {
    const reason = latestBlocker.current() || restartBlocker();
    if (reason) {
      setNotice(reason + ' 같은 설치 폴더에서 다음에 열면 적용돼요.');
      return;
    }
    const workspace = document.querySelector<HTMLElement>('.v3-root');
    if (!workspace || !('inert' in workspace) || !next.instance) {
      setNotice('이 화면에서 안전하게 다시 열 수 있는지 확인하지 못했어요. 다음 실행 때 적용돼요.');
      return;
    }
    // 서버가 작업을 멈추도록 요청하기 전에 현재 화면의 입력부터 막는다.
    workspace.inert = true;
    setRestarting(true);
    let accepted = false;
    let uncertain = false;
    try {
      let result: Update | undefined;
      try {
        result = await req<Update>('POST', '/updates/restart', { tab: tab.current });
      } catch {
        uncertain = true;
      }
      if (result && !result.restart) {
        setNotice((result.reason || '지금 다시 열 수 없어요.') + ' 다음 실행 때 적용돼요.');
        return;
      }
      accepted = Boolean(result?.restart);
      for (let attempt = 0; attempt < 45; attempt++) {
        await pause(1000);
        try {
          const available = await req<Update>('GET', '/updates/status');
          if (available.instance === next.instance) {
            if (uncertain) {
              uncertain = false;
              setNotice('다시 열기를 시작하지 못했어요. 다음 실행 때 적용돼요.');
              return;
            }
            continue;
          }
          if (available.version !== next.pending) {
            window.alert('새 판을 시작하지 못해 이전 판으로 돌아왔어요.');
          }
          window.location.reload();
          return;
        } catch {
          // 같은 주소에서 다시 응답할 때까지 기다린다.
        }
      }
      setNotice('다시 여는 데 시간이 걸려요. 같은 설치 폴더의 실행 상태를 확인한 뒤 이 화면을 새로 고쳐 주세요.');
    } catch {
      setNotice('다시 열기 결과를 확인하지 못했어요. 받은 판은 다음 실행 때 적용돼요.');
    } finally {
      if (!accepted && !uncertain) {
        workspace.inert = false;
        setRestarting(false);
      }
    }
  }

  async function run(action: UpdateAction, enabled?: boolean, autoRestart = false) {
    if (operation.current || !info?.enabled || (info.busy && action !== 'preference')) return;
    operation.current = true;
    revision.current++;
    setActionPending(action);
    setError('');
    setNotice('');
    try {
      let next = info;
      if (action !== 'apply') {
        const body = action === 'install' ? { digest: info.digest } : action === 'preference' ? { enabled } : {};
        next = await req<Update>('POST', '/updates/' + action, body);
        setInfo(next);
      }
      if ((action === 'apply' || autoRestart) && next.pending) await restart(next);
    } catch (e) {
      setError(e instanceof Error ? e.message : '업데이트를 준비하지 못했어요.');
    } finally {
      operation.current = false;
      setActionPending(undefined);
    }
  }

  return { info, busy, actionPending, error, notice, restarting, run };
}

export type StudioUpdateController = ReturnType<typeof useStudioUpdate>;

export function StudioUpdateButton({ update }: { update: StudioUpdateController }) {
  const { info, busy, actionPending, error, notice, run } = update;
  if (!info?.enabled || (!info.available && !info.pending)) return null;
  const applying = actionPending === 'install' || actionPending === 'apply';
  const rolledBack = info.failed && !info.pending ? 'v' + info.failed + ' 시작에 실패해 이전 판이에요. 눌러서 다시 받아요.' : '';
  return (
    <div className="studio-update-toolbar">
      <button className="btn studio-update-button" type="button" disabled={busy || info.busy || (!info.pending && !info.available)}
        aria-busy={applying} onClick={() => void run(info.available ? 'install' : 'apply', undefined, true)}>
        {applying ? <Activity variant="button" label={actionLabel[actionPending]}/>
          : <><ArrowDownToLine size={14} aria-hidden="true"/>업데이트 v{info.available ? info.latest : info.pending}</>}
      </button>
      {/* 알림 상자는 한 번에 하나만 뜬다: 오류·실패가 새 판 설명보다 앞선다 */}
      {info.available && info.notes && !(error || notice || rolledBack) && <span className="studio-update-message studio-update-notes" title={info.notes}><span>{info.notes}</span></span>}
      {(error || notice || rolledBack) && <span className="studio-update-message" role="status">{error || notice || rolledBack}</span>}
    </div>
  );
}

export function StudioUpdateRestart({ update }: { update: StudioUpdateController }) {
  if (!update.restarting) return null;
  return (
    <div className="studio-update-restart" role="dialog" aria-modal="true" aria-label="업데이트 적용 중">
      <div className="modal-box">
        <strong>{update.notice ? '다시 열기 상태 확인' : '커리어 스튜디오 다시 열기'}</strong>
        <p role="status">{update.notice || <Activity live={false} label="업데이트 적용 후 다시 여는 중"/>}</p>
        {update.notice && <button type="button" className="btn" onClick={() => window.location.reload()}>화면 다시 불러오기</button>}
      </div>
    </div>
  );
}

export function StudioUpdate({ update }: { update: StudioUpdateController }) {
  const { info, busy, actionPending, error, notice, run } = update;
  return (
    <section aria-label="프로그램 업데이트" style={{display:'grid', gap:8}}>
      <div style={{display:'flex', alignItems:'center', gap:10, flexWrap:'wrap'}}>
        <strong style={{fontSize:13}}>커리어 스튜디오 {info && 'v' + info.version}</strong>
        {info?.enabled && (
          <button type="button" className="btn" disabled={busy || info.busy} aria-busy={actionPending === 'check'} onClick={() => void run('check')}>
            {actionPending === 'check' ? <Activity variant="button" label={actionLabel.check}/>
              : <><RefreshCw size={14} aria-hidden="true"/>업데이트 확인</>}
          </button>
        )}
        {info?.enabled && info.available && (
          <button type="button" className="btn" disabled={busy || info.busy} aria-busy={actionPending === 'install'} onClick={() => void run('install')}>
            {actionPending === 'install' ? <Activity variant="button" label={actionLabel.install}/>
              : <><ArrowDownToLine size={14} aria-hidden="true"/>업데이트 준비</>}
          </button>
        )}
      </div>
      {info?.enabled && <label style={{fontSize:12}}>
        <input type="checkbox" checked={info.auto !== false} disabled={busy} aria-busy={actionPending === 'preference'} onChange={e => void run('preference', e.target.checked)} />
        시작할 때 새 버전 자동 확인
      </label>}
      <div role="status" style={{fontSize:12, lineHeight:1.6, color:'var(--soft)'}}>
        {error || notice || (actionPending === 'preference'
          ? <Activity live={false} label={actionLabel.preference}/>
          : info?.busy && !actionPending ? <Activity live={false} label="업데이트 작업 중"/>
          : info && (
          !info.enabled ? '설치용 프로그램에서 업데이트할 수 있어요.' :
          info.pending ? 'v' + info.pending + ' 준비 완료. 설정을 닫고 상단 업데이트 단추로 적용하거나 같은 설치 폴더에서 다시 열어 주세요.' :
          info.failed ? 'v' + info.failed + ' 시작에 실패해 이전 판으로 돌아왔어요. ‘' + (info.available ? '업데이트 준비' : '업데이트 확인') + '’를 눌러 다시 받아 주세요.' :
          info.available ? 'v' + info.latest + '을 받을 수 있어요.' :
          info.latest ? '현재 최신 버전이에요.' :
          '공개 GitHub 버전 정보만 확인해요. 로그인이나 개인 자료는 필요 없어요.'
        ))}
      </div>
    </section>
  );
}
