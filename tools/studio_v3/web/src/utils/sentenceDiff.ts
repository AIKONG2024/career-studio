// 두 원문을 그대로 둔 채 문장 또는 어절 위치만 대조한다.
export interface SentencePart {
  type: 'same' | 'del' | 'add';
  text: string;
  grouped?: boolean;
}

export function splitSentences(text: string): string[] {
  const input = text.replace(/\r\n/g, '\n');
  const out: string[] = [];
  let start = 0;
  // 긴 마침표 열을 다시 훑지 않고 공백 경계마다 직전 부호를 확인한다.
  for (const gap of input.matchAll(/\s+/gu)) {
    const at = gap.index || 0;
    let end = at - 1;
    while (end >= start && /["'”’)\]]/.test(input[end])) end--;
    if (!gap[0].includes('\n') && (end < start || !/[.!?…。]/.test(input[end]))) continue;
    const next = at + gap[0].length;
    if (input.slice(start, at).trim()) out.push(input.slice(start, next));
    start = next;
  }
  if (input.slice(start).trim()) out.push(input.slice(start));
  return out;
}

const key = (s: string) => s.normalize('NFC').replace(/\s+/g, ' ').trim();
const MAX_CELLS = 500_000;
const MAX_PARTS = 1600;

// 앞뒤가 같은 곳을 먼저 걷어 낸다. 두 쪽 모두 긴 경우에는 사이를 통째로 대조한다.
// 제한은 화면에 그릴 차이의 개수와 계산량에만 적용하고 원문은 한 글자도 생략하지 않는다.
function walk(a: string[], b: string[], visit: (kind: SentencePart['type'], i: number, j: number) => void) {
  const x = a.map(key), y = b.map(key);
  let first = 0, lastA = a.length, lastB = b.length;
  while (first < lastA && first < lastB && x[first] === y[first]) first++;
  while (lastA > first && lastB > first && x[lastA - 1] === y[lastB - 1]) {
    lastA--;
    lastB--;
  }
  const h = lastA - first, w = lastB - first;
  const grouped = (h + 1) * (w + 1) > MAX_CELLS || a.length + b.length > MAX_PARTS;
  for (let k = 0; k < first; k++) visit('same', k, k);
  const stride = w + 1;
  const matrix = grouped ? null : new Uint32Array((h + 1) * stride);
  if (matrix) {
    for (let i = h - 1; i >= 0; i--) {
      for (let j = w - 1; j >= 0; j--) {
        const pos = i * stride + j;
        matrix[pos] = x[first + i] === y[first + j] ? matrix[pos + stride + 1] + 1
          : Math.max(matrix[pos + stride], matrix[pos + 1]);
      }
    }
  }
  let i = first, j = first;
  while (i < lastA || j < lastB) {
    const pos = (i - first) * stride + j - first;
    if (matrix && i < lastA && j < lastB && x[i] === y[j]) {
      visit('same', i++, j++);
    } else if (i < lastA && (j >= lastB || !matrix || matrix[pos + stride] >= matrix[pos + 1])) {
      visit('del', i++, j);
    } else {
      visit('add', i, j++);
    }
  }
  while (i < a.length) visit('same', i++, j++);
  return grouped;
}

export function diffSentences(oldText: string, newText: string): SentencePart[] {
  const a = splitSentences(oldText), b = splitSentences(newText);
  const parts: SentencePart[] = [];
  const grouped = walk(a, b, (type, i, j) => {
    parts.push({ type, text: type === 'del' ? a[i] : b[j] });
  });
  if (!grouped) return parts;
  const chunks: SentencePart[] = [];
  for (const part of parts) {
    const previous = chunks[chunks.length - 1];
    if (previous?.type === part.type) previous.text += part.text;
    else chunks.push({ ...part, grouped: true });
  }
  return chunks;
}

export interface Phrase { changed: boolean; text: string }

function matchingPairs(a: string, b: string) {
  // 띄어쓰기와 조사만 주로 달라진 짧은 한국어 문장에도 쓰인다. 좋고 나쁨은 매기지 않는다.
  const compact = (t: string) => Array.from(t.normalize('NFC').replace(/\s+/gu, ''));
  const x = compact(a), y = compact(b);
  if (Math.min(x.length, y.length) < 10) return false;
  const left = new Map<string, number>();
  let count = 0;
  for (let i = 1; i < x.length; i++) {
    const part = x[i - 1] + x[i];
    left.set(part, (left.get(part) || 0) + 1);
  }
  for (let i = 1; i < y.length; i++) {
    const part = y[i - 1] + y[i];
    const n = left.get(part) || 0;
    if (n) { count++; left.set(part, n - 1); }
  }
  return 2 * count / (x.length + y.length - 2) >= 0.68;
}

export function comparePhrases(left: string, right: string) {
  const tokens = (text: string) => text.match(/\S+\s*|\s+/gu) || [];
  const a = tokens(left), b = tokens(right);
  const sides: { a: Phrase[]; b: Phrase[] } = { a: [], b: [] };
  let common = 0;
  const append = (parts: Phrase[], text: string, changed: boolean) => {
    const last = parts[parts.length - 1];
    if (last && last.changed === changed) last.text += text;
    else parts.push({ changed, text });
  };
  const grouped = walk(a, b, (kind, i, j) => {
    if (kind === 'same') common++;
    if (kind !== 'add') append(sides.a, a[i], kind === 'del');
    if (kind !== 'del') append(sides.b, b[j], kind === 'add');
  });
  const same = key(left) === key(right);
  const similar = same || matchingPairs(left, right);
  const highlight = !same && !grouped && common > 0 && common * 6 >= a.length + b.length;
  return { sides, same, similar, highlight };
}
