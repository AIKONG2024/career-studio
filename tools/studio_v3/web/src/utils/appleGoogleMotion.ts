// 손을 따라가는 움직임. 값은 Apple(웹 스프링 · Apple Music 반사광)과 Google(Gemini · Flow · Material 3)에서 잰 것이다.
// 끊기지 않는 등장과 퇴장은 CSS(styles.css 의 --ease-*, --spring-*)가 맡고, 도중에 목표가 바뀌는 것만 여기서 푼다.
// 서버와 시험에서도 불러올 수 있게 브라우저 기능은 부를 때만 찾는다.

export interface SpringForce { stiffness: number; damping: number }

const STEP = 1 / 240; // 1/60초로는 강성이 큰 스프링이 발산한다
const REST = 0.001;
const STANDARD = 'cubic-bezier(.2, 0, 0, 1)';

const matches = (query: string) =>
  typeof window !== 'undefined' && typeof window.matchMedia === 'function' && window.matchMedia(query).matches;

export const prefersReducedMotion = (): boolean => matches('(prefers-reduced-motion: reduce)');

/** SwiftUI 식 시간 · 튕김을 물리 계수로 (질량 1) */
export const fromDuration = (duration: number, bounce = 0): SpringForce => ({
  stiffness: (2 * Math.PI / duration) ** 2,
  damping: (1 - bounce) * 4 * Math.PI / duration,
});

/** Material 3 식 강성 · 감쇠비를 물리 계수로 */
export const fromRatio = (stiffness: number, ratio: number): SpringForce => ({
  stiffness,
  damping: 2 * ratio * Math.sqrt(stiffness),
});

/** 도중에 목표를 바꿔도 속도가 이어지는 스프링 */
export class Spring {
  value: number;
  target: number;
  velocity = 0;
  readonly stiffness: number;
  readonly damping: number;
  private readonly onUpdate: (value: number) => void;
  private previous: number;
  private left = 0;
  private frame = 0;
  private time = 0;

  constructor(value: number, { stiffness = 200, damping = 25, onUpdate = () => {} }:
    Partial<SpringForce> & { onUpdate?: (value: number) => void } = {}) {
    this.value = this.previous = this.target = value;
    this.stiffness = stiffness;
    this.damping = damping;
    this.onUpdate = onUpdate;
  }

  get settled(): boolean {
    return Math.abs(this.target - this.value) < REST && Math.abs(this.velocity) < REST;
  }

  to(target: number): void {
    this.target = target;
    if (prefersReducedMotion()) { this.jump(target); return; }
    if (this.frame || typeof requestAnimationFrame !== 'function') return;
    this.left = 0;
    this.time = performance.now();
    this.frame = requestAnimationFrame(this.tick);
  }

  jump(value: number): void {
    this.stop();
    this.velocity = 0;
    this.value = this.previous = this.target = value;
    this.onUpdate(value);
  }

  stop(): void {
    if (this.frame) cancelAnimationFrame(this.frame);
    this.frame = 0;
  }

  /** 시간을 고정 간격으로 나눠 나아간다. 화면 주사율이 달라도 같은 자리를 지난다. */
  advance(seconds: number): void {
    this.left += seconds;
    for (; this.left >= STEP; this.left -= STEP) {
      this.previous = this.value;
      this.velocity += (this.stiffness * (this.target - this.value) - this.damping * this.velocity) * STEP;
      this.value += this.velocity * STEP;
    }
  }

  private tick = (now: number) => {
    this.advance(Math.min(Math.max(now - this.time, 0) / 1000, 0.1));
    this.time = now;
    if (this.settled) { this.jump(this.target); return; }
    this.onUpdate(this.previous + (this.value - this.previous) * this.left / STEP);
    this.frame = requestAnimationFrame(this.tick);
  };
}

/** 359도에서 0도로 되감지 않고 가까운 쪽으로 도는 각도 */
export const nearestAngle = (from: number, to: number): number =>
  from + ((((to - from) % 360) + 540) % 360) - 180;

/** 포인터를 따라 도는 테두리 빛과 면 광택. el 에 --angle, --roll, --pitch 를 넣고 그림은 .specular 가 그린다. */
export function bindSpecular(el: HTMLElement): () => void {
  if (prefersReducedMotion() || !matches('(hover: hover) and (pointer: fine)')) return () => {};
  const track = (name: string) => new Spring(0, {
    stiffness: 200, damping: 25, onUpdate: v => el.style.setProperty(name, v.toFixed(3)),
  });
  const roll = track('--roll'), pitch = track('--pitch'), angle = track('--angle');
  const move = (e: PointerEvent) => {
    const { left, top, width, height } = el.getBoundingClientRect();
    if (!width || !height) return;
    const dx = e.clientX - left - width / 2, dy = e.clientY - top - height / 2;
    roll.to(dx * 2 / width);
    pitch.to(dy * 2 / height);
    angle.to(nearestAngle(angle.target, Math.atan2(dx, -dy) * 180 / Math.PI));
  };
  const leave = () => { roll.to(0); pitch.to(0); };
  el.addEventListener('pointermove', move, { passive: true });
  el.addEventListener('pointerleave', leave);
  return () => {
    el.removeEventListener('pointermove', move);
    el.removeEventListener('pointerleave', leave);
    for (const spring of [roll, pitch, angle]) spring.stop();
    for (const name of ['--roll', '--pitch', '--angle']) el.style.removeProperty(name);
  };
}

/** 놓은 자리와 속도로 멈출 칸을 고른다. 세게 튕겨도 끝 칸을 넘지 않는다. */
export const flickIndex = (value: number, velocity: number, count: number): number =>
  Math.round(Math.min(count - 1, Math.max(0, value + velocity * 0.1)));

/**
 * 칸 사이를 미끄러지는 알약. 누르기와 키보드는 원래 단추가 그대로 맡고 여기서는 끌기와 튕기기만 더한다.
 * onSelectIndex 가 약속을 돌려주면, 옮기지 못했을 때(저장 확인에서 취소) 알약을 지금 칸으로 되돌린다.
 */
export function bindSegmentedDrag(
  el: HTMLElement, count: number, getIndex: () => number, onSelectIndex: (index: number) => void | Promise<unknown>,
): { sync: (index?: number) => void; destroy: () => void } {
  const clamp = (v: number) => Math.min(count - 1, Math.max(0, v));
  const pill = new Spring(clamp(getIndex()), {
    ...fromRatio(1400, 0.9), onUpdate: v => el.style.setProperty('--position', clamp(v).toFixed(4)),
  });
  let drag: { x: number; from: number; step: number; time: number; velocity: number } | null = null;
  let dragged = false, dead = false;
  const timers = new Set<number>();
  const later = (fn: () => void, ms: number) => {
    const id = window.setTimeout(() => { timers.delete(id); fn(); }, ms);
    timers.add(id);
  };
  const sync = (index = getIndex()) => { if (!drag || !dragged) pill.to(clamp(index)); };

  const down = (e: PointerEvent) => {
    if (e.button || !e.isPrimary) return;
    const style = getComputedStyle(el);
    const step = (el.clientWidth - parseFloat(style.paddingLeft) - parseFloat(style.paddingRight)) / count;
    dragged = false;
    drag = step > 0 ? { x: e.clientX, from: pill.value, step, time: e.timeStamp, velocity: 0 } : null;
  };
  const move = (e: PointerEvent) => {
    if (!drag || !e.isPrimary) return;
    if (!e.buttons) { drag = null; return; } // 밖에서 손을 뗀 뒤 돌아왔다
    if (!dragged && Math.abs(e.clientX - drag.x) < 4) return;
    if (!dragged) {
      dragged = true;
      el.setPointerCapture(e.pointerId);
      el.classList.add('is-dragging');
    }
    const next = clamp(drag.from + (e.clientX - drag.x) / drag.step);
    const dt = (e.timeStamp - drag.time) / 1000;
    if (dt > 0) drag.velocity = (next - pill.value) / dt;
    drag.time = e.timeStamp;
    pill.jump(next);
  };
  const release = (e: PointerEvent) => {
    const last = drag;
    drag = null;
    if (!last || !dragged) return;
    el.classList.remove('is-dragging');
    later(() => { dragged = false; }, 0); // 바로 뒤따르는 click 하나만 막는다
    if (e.type === 'pointercancel') { pill.to(clamp(getIndex())); return; }
    const velocity = e.timeStamp - last.time > 80 ? 0 : last.velocity; // 멈췄다 놓으면 튕겨 나가지 않는다
    const index = flickIndex(pill.value, velocity, count);
    pill.velocity = velocity;
    pill.to(index);
    if (index === getIndex()) return;
    void Promise.resolve(onSelectIndex(index)).catch(() => {}).then(() => {
      if (!dead) later(() => sync(), 150);
    });
  };
  const click = (e: MouseEvent) => {
    if (!dragged || !e.detail) return; // detail 0 은 키보드로 누른 것
    e.preventDefault();
    e.stopPropagation();
  };

  el.classList.add('is-spring');
  pill.jump(pill.value);
  el.addEventListener('pointerdown', down);
  el.addEventListener('pointermove', move);
  el.addEventListener('pointerup', release);
  el.addEventListener('pointercancel', release);
  el.addEventListener('click', click, true);
  return {
    sync,
    destroy() {
      dead = true;
      pill.stop();
      timers.forEach(id => window.clearTimeout(id));
      el.classList.remove('is-spring', 'is-dragging');
      el.removeEventListener('pointerdown', down);
      el.removeEventListener('pointermove', move);
      el.removeEventListener('pointerup', release);
      el.removeEventListener('pointercancel', release);
      el.removeEventListener('click', click, true);
    },
  };
}

/** 올려 두면 폭과 상관없이 6px 만 커지게 하는 배율을 --lift 에 넣는다 */
export function bindLift(el: HTMLElement): () => void {
  if (typeof ResizeObserver !== 'function') return () => {};
  const watch = new ResizeObserver(() => {
    const w = el.offsetWidth;
    if (w) el.style.setProperty('--lift', ((w + 6) / w).toFixed(5));
  });
  watch.observe(el);
  return () => { watch.disconnect(); el.style.removeProperty('--lift'); };
}

const SLIDE = 'slide-panel';

/** 하던 미끄러짐을 지우고 CSS 가 정한 자리로 되돌린다 */
export function clearSlide(el: HTMLElement): void {
  el.getAnimations().filter(a => a.id === SLIDE).forEach(a => a.cancel());
  el.inert = false;
}

/** 옆 패널: 들어올 때 100%, 나갈 때 50% 만 움직인다. 도중에 뒤집으면 지금 자리에서 이어 간다. */
export function slidePanel(el: HTMLElement, open: boolean): Animation {
  const shown = { transform: 'none', opacity: '1' };
  const { transform, opacity } = getComputedStyle(el);
  const old = el.getAnimations().filter(a => a.id === SLIDE);
  const from = old.some(a => a.playState === 'running') ? { transform, opacity }
    : open ? { transform: 'translateX(100%)', opacity: '0' } : shown;
  old.forEach(a => a.cancel()); // 닫을 때 남긴 마지막 자리를 지우지 않으면 다시 연 뒤 사라진다
  el.inert = !open;
  return el.animate([from, open ? shown : { transform: 'translateX(50%)', opacity: '0' }], {
    id: SLIDE, duration: prefersReducedMotion() ? 0 : 300, easing: STANDARD, fill: open ? 'none' : 'forwards',
  });
}
