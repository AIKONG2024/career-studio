// 서류 쓰는 방이 쓰는 고정 값
export type DocTab = 'cover' | 'resume' | 'portfolio';
export type AppealStopValue = 0 | 25 | 50 | 75 | 100;

export const APPEAL_STOPS: { value: AppealStopValue; short: string; label: string; hint: string }[] = [
  { value: 0, short: '건조', label: '건조·사실', hint: '꾸밈없이 사실·행동·결과만 간결하게 정리' },
  { value: 25, short: '담백', label: '담백', hint: '꾸미는 말 없이 담백하게' },
  { value: 50, short: '표준', label: '표준', hint: '문항에 대한 답을 먼저, 꾸밈은 적게' },
  { value: 75, short: '근거', label: '근거 강조', hint: '그렇게 정한 까닭과 확인된 숫자를 앞쪽에' },
  { value: 100, short: '임팩트', label: '임팩트 선택', hint: '직접 한 일을 앞에 두고 면접 예상 질문 두 개도 함께' },
];

export const DRAFT_GOOD_TAGS = ['내 말투 맞음', '자연스러운 호흡', '현장감 살아남', '담백한 마무리'];
export const DRAFT_BAD_TAGS = ['AI 카피 느낌', '과장·억지 연결', '너무 압축됨', '내 말투 아님', '공고 용어 억지'];
export const AB_REASON_TAGS = ['더 사람 같음', '호흡이 자연스러움', '내 경험이 잘 살아남', '도입이 자연스러움'];
