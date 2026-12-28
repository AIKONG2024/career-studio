/** 한 번에 한 요청만 보여 주고, 늦은 응답은 원래 요청에만 돌려준다. */
export interface ApprovalRequest<T> {
  readonly id: number;
  readonly preview: T;
  readonly signal: AbortSignal;
}

export function createApprovalQueue<T>(show: (request: ApprovalRequest<T> | null) => void) {
  interface Entry extends ApprovalRequest<T> {
    finish: (approved: boolean) => void;
  }
  let nextId = 0;
  const entries: Entry[] = [];

  function remove(item: Entry, approved: boolean) {
    const index = entries.indexOf(item);
    if (index < 0) return;
    entries.splice(index, 1);
    item.finish(approved);
    if (index === 0) show(entries[0] || null);
  }

  function enqueue(preview: T, parent?: AbortSignal): Promise<boolean> {
    if (parent?.aborted) return Promise.resolve(false);
    return new Promise(resolve => {
      const controller = new AbortController();
      const cancel = () => remove(item, false);
      const item: Entry = {
        id: ++nextId, preview, signal: controller.signal,
        finish(approved) {
          parent?.removeEventListener('abort', cancel);
          if (!approved) controller.abort();
          resolve(approved);
        },
      };
      parent?.addEventListener('abort', cancel, { once: true });
      entries.push(item);
      if (entries.length === 1) show(item);
    });
  }

  return {
    enqueue,
    pending: () => entries.length > 0,
    settle(item: ApprovalRequest<T> | null, approved: boolean) {
      // 앞 창을 닫은 뒤 끝난 POST로 다음 요청까지 승인하지 않는다.
      if (item && item === entries[0]) remove(entries[0], approved);
    },
    clear() {
      const pending = entries.splice(0);
      for (const item of pending) item.finish(false);
      if (pending.length) show(null);
    },
  };
}
