/**
 * 서버(Python len())와 같은 유니코드 글자(코드포인트) 단위로 글자 수를 센다.
 * 이모지처럼 UTF-16 대리쌍(surrogate pair)을 쓰는 글자도 1자로 센다.
 */
export function countChars(text: string): number {
  return Array.from(text || '').length;
}

export function countCharsNoSpace(text: string): number {
  return Array.from((text || '').replace(/\s+/g, '')).length;
}

export interface CharLimitSummary {
  isOver: boolean;
  overBy: number;
  rawPct: number;
  barPct: number;
  label: string;
}

export function formatCharLimitSummary(charCount: number, limit: number): CharLimitSummary {
  if (!limit || limit <= 0) {
    return { isOver: false, overBy: 0, rawPct: 0, barPct: 0, label: '' };
  }
  const rawPct = Math.round((charCount / limit) * 100);
  const barPct = Math.min(100, rawPct);
  if (charCount > limit) {
    const overBy = charCount - limit;
    return {
      isOver: true,
      overBy,
      rawPct,
      barPct: 100,
      label: `${charCount} / ${limit}자 · ${overBy}자 넘었어요`,
    };
  }
  return {
    isOver: false,
    overBy: 0,
    rawPct,
    barPct,
    label: `목표 ${limit}자 (${rawPct}%)`,
  };
}
