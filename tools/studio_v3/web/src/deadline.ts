export const DEADLINE_UNREAD = '날짜를 읽지 못해 남은 날을 세지 않아요';

/** 날짜도 '상시' 같은 말도 아닌 글. 저장은 되지만 남은 날을 세지 못해 칸 아래에 알린다. */
export function deadlineUnreadable(text: string): boolean {
  const t = text.trim();
  return !!t && !/상시|수시|채용\s*시/.test(t) && !/\d{1,2}\s*[.\-/월]\s*\d{1,2}/.test(t);
}
