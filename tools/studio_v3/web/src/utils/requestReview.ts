import type { StreamPayload } from '../api';

export const MESSAGE_LIMIT = 100_000;

export function characterCount(text: string) {
  // 서버의 Python len과 일치시킨다. 이모지 한 글자를 UTF-16 두 칸으로 세지 않는다.
  let n = 0;
  for (const _ of text) n++;
  return n;
}

export function messageProblem(message: string): string {
  if (message.length <= MESSAGE_LIMIT) return '';
  const n = characterCount(message);
  return n > MESSAGE_LIMIT
    ? `입력한 ${n.toLocaleString()}자를 나눠서 보내 주세요. 한 번에 ${MESSAGE_LIMIT.toLocaleString()}자까지 보낼 수 있어요.`
    : '';
}

// 미리 본 재료가 바뀐 사이에 예전 확인으로 전송하지 않는다. 화면을 떠날 때 입력은 따로 보관한다.
function fingerprint(body: StreamPayload) {
  const data = { ...body, message: body.message.trim() };
  for (const k of ['plan_mode', 'ab_mode', 'compare_mode', 'split_mode'] as const) if (!data[k]) delete data[k];
  if (!data.exclude_items?.length) delete data.exclude_items;
  delete data.request_key;
  // 실제 전송 JSON에서 빠지는 undefined 속성, 키 순서와 선택 해제 순서 차이를 없앤다.
  if (data.exclude_items) data.exclude_items = [...new Set(data.exclude_items)].sort();
  return JSON.stringify(Object.entries(data).filter(([, value]) => value !== undefined).sort(([a], [b]) => a < b ? -1 : a > b ? 1 : 0));
}

const visible = new Map<string, { body: string; key: string }>();

export function rememberReview(payload: StreamPayload, key: string) {
  const scope = payload.scope_key;
  const review = { body: fingerprint(payload), key };
  visible.set(scope, review);
  return () => { if (visible.get(scope) === review) visible.delete(scope); };
}

export function reviewedPayload(payload: StreamPayload): StreamPayload {
  const match = visible.get(payload.scope_key);
  if (payload.request_key || !match || match.body !== fingerprint(payload)) return payload;
  return { ...payload, request_key: match.key };
}
