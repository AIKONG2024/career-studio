// 내 경험 첫 화면의 순수 함수. 화면 없이 시험할 수 있게 따로 둔다
import type { SourceItem, SourceKind } from '../types';
import type { SourceSortKey } from './sourceSearch';

/** 목록에서 보는 갈래. 처음에는 가리지 않고 모두 보인다. */
export type ListKind = SourceKind | 'all';
export type ListStatus = 'all' | 'confirmed' | 'draft';

export const LIST_KINDS: { id: ListKind; label: string }[] = [
  { id: 'all', label: '모두' },
  { id: 'experience', label: '경험' },
  { id: 'credential', label: '이력 · 자격' },
  { id: 'perspective', label: '내 생각' },
  { id: 'artifact', label: '자료' },
];

export const LIST_STATUSES: { id: ListStatus; label: string }[] = [
  { id: 'all', label: '모두' },
  { id: 'draft', label: '정리 중' },
  { id: 'confirmed', label: '확정됨' },
];

export const LIST_SORTS: { id: SourceSortKey; label: string }[] = [
  { id: 'updated', label: '최근' },
  { id: 'title', label: '이름' },
  { id: 'period', label: '기간' },
];

/** 갈래를 고르지 않았을 때 새로 만들거나 가져오는 것은 '경험'이다. */
export const kindForNew = (kind: ListKind): SourceKind => (kind === 'all' ? 'experience' : kind);

/** 갈래를 골라 보던 중에 다른 갈래의 카드를 열면 그 갈래로 따라간다. 모두 보던 중이면 그대로 둔다. */
export const followKind = (now: ListKind, opened: SourceKind): ListKind => (now === 'all' ? now : opened);

const LINE_KEYS = [
  'summary', 'stance', 'role', 'detail', 'caption', 'context', 'decision', 'action',
  'result_qual', 'result_metric', 'insight', 'story', 'raw_text',
];

/** 목록에 보일 한 줄. 사용자가 적은 글의 첫 줄만 그대로 쓰고, 없으면 빈 글이다. */
export function firstLine(source: Pick<SourceItem, 'blocks'>): string {
  for (const key of LINE_KEYS) {
    const line = (source.blocks?.[key] || '').split('\n').map((x) => x.trim()).find(Boolean);
    if (line) return line;
  }
  return '';
}

/** 고친 날을 짧게. 모르는 날짜는 적지 않는다. */
export function editedWhen(updatedAt: string | undefined, now: Date = new Date()): string {
  const at = new Date(updatedAt || '');
  if (Number.isNaN(at.getTime())) return '';
  const day = (d: Date) => Date.UTC(d.getFullYear(), d.getMonth(), d.getDate()) / 86_400_000;
  const gap = day(now) - day(at);
  if (gap <= 0) return '오늘';
  if (gap === 1) return '어제';
  if (gap < 7) return `${gap}일 전`;
  const md = `${at.getMonth() + 1}월 ${at.getDate()}일`;
  return at.getFullYear() === now.getFullYear() ? md : `${at.getFullYear()}년 ${md}`;
}

/** 접어 둔 분류가 목록을 줄이고 있으면 무엇으로 줄였는지 알린다. */
export function filterLabel(kind: ListKind, status: ListStatus, sort: SourceSortKey): string {
  return [
    kind !== 'all' && LIST_KINDS.find((x) => x.id === kind)?.label,
    status !== 'all' && LIST_STATUSES.find((x) => x.id === status)?.label,
    sort !== 'updated' && `${LIST_SORTS.find((x) => x.id === sort)?.label}순`,
  ].filter(Boolean).join(', ');
}

/** 이어 쓸 경험은 아무것도 가리지 않은 목록에서만 크게 보인다. */
export function splitLead<T>(items: T[], plain: boolean): { lead: T | null; rest: T[] } {
  return plain && items.length > 0 ? { lead: items[0], rest: items.slice(1) } : { lead: null, rest: items };
}

/** 위아래 화살표로 옮겨 갈 자리. 옮기지 않으면 -1 */
export function stepIndex(key: string, now: number, count: number): number {
  if (count === 0) return -1;
  if (key === 'ArrowDown') return Math.min(count - 1, now + 1);
  if (key === 'ArrowUp') return Math.max(0, now - 1);
  if (key === 'Home') return 0;
  if (key === 'End') return count - 1;
  return -1;
}
