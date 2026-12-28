import type { BackgroundRunItem } from '../api_runs';
import type { StreamIdentity, StreamPresence } from './streamClient';

type Entry = { run: BackgroundRunItem; text: string };
const preparing = '요청을 준비하고 있어요.';

/** 서버 목록이 도착하기 전과 화면에 다시 들어왔을 때를 잇는다. 이 창의 메모리에서만 쓴다. */
export function createStreamPresence(changed: () => void) {
  const entries = new Set<Entry>();
  const listeners = new Map<string, Set<() => void>>();
  const ended = new Set<string>();
  const publishText = (scope: string) => listeners.get(scope)?.forEach(fn => fn());

  function begin(identity: StreamIdentity, docKind: string): StreamPresence {
    const { source_id = '', target_id = '', output_id = '', scope_key, agent = '' } = identity;
    const mode = identity.mode === 'source_chat' || identity.mode === 'target_intel' ? identity.mode : 'write';
    const run: BackgroundRunItem = {
      run_id: '', scope_key, mode, target_id, output_id, source_id, doc_kind: docKind,
      agent_id: agent, company: '', status: 'running', started_at: new Date().toISOString(),
      label: mode === 'source_chat' ? '경험 정리' : mode === 'target_intel' ? '기업 분석' : '서류 작성',
      stage: preparing, finished_at: '', error_message: '', has_proposals: false, unread: false,
    };
    const entry = { run, text: '' };
    entries.add(entry);
    changed();
    return {
      meta(id, agentId) {
        entry.run = { ...entry.run, run_id: id, agent_id: agentId, stage: '' };
        changed();
      },
      status(stage) {
        if (entry.run.stage === stage) return;
        entry.run = { ...entry.run, stage };
        changed();
      },
      append(text) {
        // 표시용 본문은 초안 데이터 앞부분까지만 보관한다. 저장할 답은 서버가 갖고 있다.
        if (entry.text.length >= 65536) return;
        entry.text += text.slice(0, 65536 - entry.text.length);
        publishText(scope_key);
      },
      reset() {
        entry.text = '';
        publishText(scope_key);
      },
      end(terminal) {
        if (!entries.delete(entry)) return;
        if (entry.run.run_id && terminal) ended.add(entry.run.run_id);
        entry.text = '';
        changed();
        publishText(scope_key);
      },
    };
  }

  function combine(active: BackgroundRunItem[], recent: BackgroundRunItem[]) {
    const finished = new Set(recent.map(item => item.run_id));
    const result = active.filter(run => !ended.has(run.run_id) && !finished.has(run.run_id));
    for (const { run } of entries) {
      if (run.run_id && (finished.has(run.run_id) || ended.has(run.run_id))) continue;
      const i = result.findIndex(item => item.scope_key === run.scope_key);
      if (i < 0) result.push(run);
      else if (run.run_id && result[i].run_id === run.run_id && run.stage) {
        result[i] = { ...result[i], stage: run.stage };
      }
    }
    return result;
  }

  function received(active: BackgroundRunItem[]) {
    // 목록을 받기 전 끝난 실행이 늦은 응답으로 다시 떠오르지 않게 한다.
    for (const id of ended) if (!active.some(item => item.run_id === id)) ended.delete(id);
  }

  const readText = (scope: string, id: string) => {
    if (id) for (const entry of entries) {
      if (entry.run.run_id === id && entry.run.scope_key === scope) return entry.text;
    }
    return '';
  };
  const subscribeText = (scope: string, fn: () => void) => {
    const group = listeners.get(scope) || new Set();
    listeners.set(scope, group);
    group.add(fn);
    return () => {
      group.delete(fn);
      if (!group.size) listeners.delete(scope);
    };
  };
  return { begin, combine, received, readText, subscribeText };
}
