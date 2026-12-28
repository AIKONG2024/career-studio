import type { CrossCheckReport } from '../../api_freepass';
import { startLocalJob } from '../../utils/localActivity';
import type { ExportPrivacy, Format, Kind, NumberCheckEntry, PickedSelectionState, SheetCheckState } from './submission';

export type SubmissionChecks = {
  key: string;
  entries: Record<string, NumberCheckEntry>;
  sheet: SheetCheckState;
  pending: boolean;
  retrying: boolean;
};

export type LocalChecks = {
  key: string;
  done: boolean;
  failed: boolean;
  compared: boolean;
  coachFailed: boolean;
  overlaps: { id: string; count: number }[];
  coach: { id: string; label: string }[];
};

export type CrossCheck = {
  key: string;
  status: 'loading' | 'ready' | 'failed';
  report: CrossCheckReport | null;
};

export type Preview = { key: string } & (
  { status: 'loading' | 'failed' }
  | { status: 'ready'; html: string }
);

type Exporting = { kind?: Kind; format?: Format; label: string };
type ReadJob = 'checks' | 'cross' | 'local' | 'preview';

export class SubmissionSession {
  checks?: SubmissionChecks;
  local?: LocalChecks;
  cross?: CrossCheck;
  preview?: Preview;
  exporting?: Exporting;
  privacy?: ExportPrivacy;
  selection: PickedSelectionState | null = null;
  editable = false;
  opened?: Kind;
  answersOpen = false;
  revision = 0;
  exportVersion = '';
  view?: { onReload: () => Promise<void> };

  private listeners = new Set<() => void>();
  private readers = new Map<ReadJob, AbortController>();

  constructor(readonly targetId: string) {}

  get active() {
    return Boolean(this.exporting || this.listeners.size || this.readers.size);
  }

  subscribe(listener: () => void) {
    this.listeners.add(listener);
    return () => {
      this.listeners.delete(listener);
      pruneSessions();
    };
  }

  publish() {
    for (const listener of this.listeners) listener();
  }

  activity(label: string) {
    const finish = startLocalJob({ label, where: { space: 'targets', targetId: this.targetId, targetStep: 'write', docTab: 'submit' } });
    return () => {
      finish();
      pruneSessions(this.targetId);
    };
  }

  read(kind: ReadJob, label: string, work: (signal: AbortSignal) => Promise<void>) {
    this.stop(kind);
    const controller = new AbortController();
    this.readers.set(kind, controller);
    const finish = this.activity(label);
    const settle = () => {
      if (this.readers.get(kind) !== controller) return;
      this.readers.delete(kind);
      finish();
    };
    controller.signal.addEventListener('abort', settle, { once: true });
    void work(controller.signal).finally(settle);
  }

  stop(kind: ReadJob) {
    this.readers.get(kind)?.abort();
  }

  forgetPreview() {
    this.stop('preview');
    this.preview = undefined;
  }

  invalidate() {
    this.revision++;
    for (const controller of this.readers.values()) controller.abort();
    this.checks = this.local = this.cross = this.preview = undefined;
    this.selection = null;
    this.editable = false;
    this.opened = undefined;
    this.answersOpen = false;
    this.publish();
  }
}

const sessions = new Map<string, SubmissionSession>();
const maxCachedTargets = 6;
if (typeof window !== 'undefined') {
  window.addEventListener('jaso:data-restored', () => {
    for (const session of sessions.values()) session.invalidate();
  });
}

function pruneSessions(keepId?: string) {
  for (const [id, previous] of sessions) {
    if (sessions.size <= maxCachedTargets) break;
    if (id !== keepId && !previous.active) sessions.delete(id);
  }
}

// 브라우저에서 상위 화면이 다시 만들어져도 같은 지원서의 작업을 이어 간다.
export function submissionSession(targetId: string): SubmissionSession {
  const session = sessions.get(targetId) ?? new SubmissionSession(targetId);
  sessions.delete(targetId);
  sessions.set(targetId, session);
  pruneSessions(targetId);
  return session;
}
