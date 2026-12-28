/**
 * 같은 자료를 동시에 여는 화면은 진행 중인 조회만 공유한다.
 * 개별 화면의 취소는 그 화면에만 적용한다. 응답이 오면 본문을 따로 보관하지 않는다.
 */
export function pendingRead<T>() {
  const tasks = new Map<string, Promise<T>>();
  function read(key: string, load: () => Promise<T>, signal?: AbortSignal): Promise<T> {
    if (signal?.aborted) return Promise.reject(new DOMException('취소됨', 'AbortError'));
    let task = tasks.get(key);
    if (!task) {
      task = load().finally(() => { if (tasks.get(key) === task) tasks.delete(key); });
      tasks.set(key, task);
    }
    if (!signal) return task;
    return new Promise((resolve, reject) => {
      const abort = () => reject(new DOMException('취소됨', 'AbortError'));
      signal.addEventListener('abort', abort, { once: true });
      task.then(resolve, reject).finally(() => signal.removeEventListener('abort', abort));
    });
  }
  return read;
}
