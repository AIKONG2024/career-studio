export interface RowBox { top: number; bottom: number }

/**
 * 줄이 반만 보이지 않는 높이. rows 는 내용 맨 위에서 잰 자리, tail 은 아래 '더 있어요' 줄의 높이.
 * 다 들어가거나 줄 하나도 온전히 못 담으면 null(원래 높이를 그대로 써요).
 */
export function fitRowHeight(rows: RowBox[], total: number, cap: number, tail: number): number | null {
  if (total <= cap) return null;
  const cut = cap - tail;
  const over = rows.find((r) => r.top < cut && r.bottom > cut);
  if (!over) return cap;
  if (!rows.some((r) => r.bottom <= over.top)) return null;
  return over.top - 4 + tail;
}
