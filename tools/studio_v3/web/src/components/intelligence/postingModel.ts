import type { PostingSource, PostingPreview } from '../../api_posting';
import type { PostingOptions } from '../../utils/postingSession';
import type { PostingRole } from './PostingReview';

export function initialPosting({ input, target }: PostingOptions): PostingSource {
  return {
    text: target?.posting_text || input.posting_text || '', title: '', extra: '', extra_for: '',
    role_hint: '', selected_id: '',
  };
}

export function selectCandidate(roles: PostingRole[], lastId: string, lastName: string) {
  if (!roles.length) return undefined;
  if (roles.length === 1) return roles[0];
  // 여러 직무가 새로 나오면 첫 항목이나 직무 추정값으로 정하지 않는다.
  const previous = roles.find(r => r.id === lastId && (!lastName || r.name === lastName));
  if (previous) return previous;
  const sameName = lastName && lastId ? roles.filter(r => r.name === lastName) : [];
  return sameName.length === 1 ? sameName[0] : undefined;
}

export const joinText = (...parts: string[]) => [...new Set(parts.map(p => p.trim()).filter(Boolean))].join('\n\n');

export function selectedText(data: PostingPreview, role: PostingRole | undefined) {
  if (data.extra_conflict || data.needs_scope || !role && data.roles.length) return '';
  return role
    ? joinText(role.text, data.extra_for === role.id ? data.extra : '', data.common)
    : joinText(data.text, data.extra);
}

export function companyDiffers(company: string, detected: string) {
  const name = (value: string) => value.normalize('NFC').toLowerCase()
    .replace(/\s+/g, '').replace(/^(?:주식회사|㈜|\(주\))|(?:주식회사|㈜|\(주\))$/g, '');
  return Boolean(name(company) && name(detected) && name(company) !== name(detected));
}

/** 추가 자료가 이미 특정 직무에 속하면 선택을 바꿔도 다른 직무에 배정하지 않는다. */
export function scopeAfterChoice(source: PostingSource, data: PostingPreview, id: string) {
  if (data.needs_scope || !source.extra.trim()) return id;
  return source.extra_for;
}

export function roleFields(data: PostingPreview, role: PostingRole | undefined) {
  return {
    deadline: role?.deadline || data.deadline || '',
    questions: joinText(role?.questions_raw || '', data.questions_raw),
  };
}

export function sourceOf(p: PostingSource): PostingSource {
  return {
    text: p.text, extra: p.extra, extra_for: p.extra_for, role_hint: p.role_hint,
    title: p.title, selected_id: p.selected_id,
  };
}

/** 앞뒤 공백 대신 실제로 달라진 줄만 대조한다. 같은 줄이 여러 번 나와도 개수가 맞아야 지운다. */
function diffLines(lines: string[], reference: string[]) {
  const counts = new Map<string, number>();
  for (const line of reference) counts.set(line, (counts.get(line) ?? 0) + 1);
  return lines.filter(line => {
    const n = counts.get(line);
    if (!n) return true;
    counts.set(line, n - 1);
    return false;
  });
}

export function changes(original: string, next: string) {
  const split = (text: string) => text.trim().split('\n').map(line => line.trim()).filter(Boolean);
  const a = split(original), b = split(next);
  const removed = diffLines(a, b);
  const added = diffLines(b, a);
  return { removed, added, reordered: !removed.length && !added.length && a.join('\n') !== b.join('\n') };
}
