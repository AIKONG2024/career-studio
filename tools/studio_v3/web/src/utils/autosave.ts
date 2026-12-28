/** 치다가 이만큼 멈추면 커서를 둔 채로 저장해요. */
export const AUTOSAVE_PAUSE_MS = 1200;

/** 쉬지 않고 이어 쳐도 이만큼에 한 번은 저장해요(길게 이어 치다 꺼져도 그 뒤의 글만 잃게). */
export const AUTOSAVE_MAX_WAIT_MS = 10_000;

/** 멈추면 저장하는 시계 하나. 칠 때마다 다시 감되, 처음 감은 때부터 AUTOSAVE_MAX_WAIT_MS 를 넘기지 않아요. */
export class PauseTimer {
  private id: ReturnType<typeof setTimeout> | null = null;
  private since: number | null = null;

  start(save: () => void, pauseMs: number): void {
    if (this.id !== null) clearTimeout(this.id);
    const now = Date.now();
    if (this.since === null) this.since = now;
    const wait = Math.min(pauseMs, this.since + AUTOSAVE_MAX_WAIT_MS - now);
    this.id = setTimeout(() => {
      this.id = null;
      this.since = null;
      save();
    }, Math.max(0, wait));
  }

  stop(): void {
    if (this.id !== null) clearTimeout(this.id);
    this.id = null;
    this.since = null;
  }
}

/** 서버가 다듬는 것(NFC)만 다른 글은 같은 글로 봐요. */
export const sameText = (a: string, b: string): boolean => a.normalize('NFC') === b.normalize('NFC');
