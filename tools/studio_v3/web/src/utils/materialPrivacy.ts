// AI 요청이 시작되기 전에 멈춘 경우와, 전송 후 응답이 끊긴 경우를 구분한다.
const stopped = new Set([
  'bad_reference', 'reference_unavailable', 'reference_changed',
  'restricted_material', 'stale_materials', 'plan_unavailable', 'materials_changed',
  'stale_sentences', 'empty_reading', 'run_in_progress', 'prompt_too_long',
]);

export function notSent(code?: unknown): boolean {
  return typeof code === 'string' && stopped.has(code);
}

export function materialExplanation(data: {code?:unknown; material_label?:unknown; error?:unknown; material?:unknown} | null) {
  if (data?.code !== 'restricted_material') return '';
  // 원문, 숫자, 파일명 또는 내부 키는 오류 응답에서 그대로 표시하지 않는다.
  const label = typeof data.material_label === 'string' && /^[가-힣 ·]{1,34}$/.test(data.material_label)
    ? data.material_label.trim() : '보낼 글';
  const unverified = typeof data.error === 'string' && data.error.includes('확인하지 않은 수치');
  let next = unverified
    ? '경험에서 수치를 확인하거나, 이 칸을 수치 없이 정리해 주세요.'
    : '이 칸을 공개할 수 있는 표현으로 바꿔 저장해 주세요.';
  if (data.material === 'source_card' && label === '가져온 원문') {
    next = unverified
      ? '이 원문에서 나눈 카드에도 같은 문장이 있다면 해당 카드의 ‘숫자와 근거’에서 수치를 확인해 주세요.'
      : '같은 문장이 있는 경험 카드의 공개 범위를 살펴보세요. 해당 수치를 뺀 글로도 나눌 수 있어요.';
  }
  if (data.material === 'waiting_draft') next = '‘저장한 글’을 고쳐 달라고 하거나 새 초안을 요청해 주세요.';
  return '‘' + label + '’에 ' + (unverified ? '확인 전인 수치' : '공개가 제한된 수치') +
    '가 있어 보내지 않았어요. ' + next + ' 원문은 그대로예요.';
}

export function privateNote(notes?: string[]) {
  return notes?.find(note => /공개 범위|공개 제한|공개할 수 없|확인 전 수치|확인하지 않은 수치/.test(note)) || '';
}
