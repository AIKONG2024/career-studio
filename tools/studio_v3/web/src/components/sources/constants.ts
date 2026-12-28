// 내 경험 화면의 상수
import type { SourceKind } from '../../types';
import { SOURCE_KIND_OPTIONS } from '../SourceKindCreateDialog';

export const INTERVIEW_START = '이 메모로 경험을 정리해 주세요. 더 알아야 할 게 있으면 하나씩 묻고, 충분하면 제 말투를 살려 초안을 보여 주세요.';

export const KIND_TABS: { id: SourceKind; label: string; emptyHint: string }[] = [
  { id: 'experience', label: '경험 · 프로젝트', emptyHint: '아직 등록된 경험이 없어요. 편하게 첫 경험을 적어 두거나 대화로 정리해 보세요.' },
  { id: 'credential', label: '이력 · 자격', emptyHint: '학력, 경력, 교육, 수상, 자격증을 한 줄씩 정리해 두세요.' },
  { id: 'perspective', label: '내 관점 · 생각', emptyHint: '일하는 원칙, 직무에 끌린 이유, 입사 후 방향을 정리해 두세요.' },
  { id: 'artifact', label: '증빙 · 자료', emptyHint: '포트폴리오나 면접에 꺼내 쓸 이미지, 보고서, 링크를 모아 두세요.' },
];

export const BLOCK_SPECS: Record<SourceKind, { key: string; label: string; hint: string; multiline?: boolean }[]> = {
  experience: [
    { key: 'summary', label: '한 줄 핵심', hint: '이 경험을 한 문장으로 요약하면 어떤 일인가요?', multiline: false },
    { key: 'context', label: '배경 · 문제', hint: '원래 무엇이 막혀 있었고, 처음에 가장 막막하거나 헷갈렸던 장면은?' },
    { key: 'decision', label: '핵심 선택과 이유', hint: '처음 시도했다가 바꾼 계기나, 다른 대안 대신 이 방법을 고른 이유는?' },
    { key: 'action', label: '내가 직접 한 행동', hint: '팀 몫과 구분해 내가 직접 기획·설득·실행한 일은 무엇인가요?' },
    {
      key: 'result_qual',
      label: '바뀐 모습(글)',
      hint: '숫자는 아래 표에 따로 적고, 여기에는 달라진 장면·상대 반응·표준 채택 같은 바뀐 모습을 글로 적어 주세요.',
    },
    { key: 'insight', label: '배운 점 · 직무 연결', hint: '이 경험에서 남긴 나만의 기준이나 다른 일에도 써먹을 교훈은?' },
  ],
  credential: [
    { key: 'category', label: '분류', hint: '경력 / 학력 / 교육 / 수상 / 자격·어학', multiline: false },
    { key: 'role', label: '직책 · 전공 · 자격명', hint: '예: 생산실습 인턴 / 산업공학 전공 / ADsP', multiline: false },
    { key: 'detail', label: '세부 내용 · 성과', hint: '주요 활동, 성적, 등급, 특이사항' },
    { key: 'proof', label: '증빙 메모', hint: '성적증명서, 수료증, 자격번호 등', multiline: false },
  ],
  perspective: [
    { key: 'topic', label: '주제', hint: '예: 내가 일하는 기준 / 이 직무를 선택한 이유 / 강점과 약점', multiline: false },
    { key: 'stance', label: '핵심 관점 한 줄', hint: '내가 믿는 원칙이나 입장을 한 문장으로 정리해 보세요.' },
    { key: 'story', label: '그렇게 생각하게 된 근거 경험', hint: '이 관점이 만들어진 실제 계기나 사건' },
    { key: 'future', label: '현업 적용 방향', hint: '실제 팀에 들어가 이 관점을 어떻게 실천할지' },
  ],
  artifact: [
    { key: 'caption', label: '자료 설명', hint: '이 이미지·보고서·링크가 무엇을 보여 주는지 한 줄로 적어 주세요.' },
    { key: 'link_url', label: '링크 주소 (선택)', hint: 'GitHub, 노션, 블로그, 발표 자료 링크', multiline: false },
    { key: 'related_note', label: '어느 경험·역량의 증거인가요?', hint: '연결할 경험 이름이나 면접 때 강조할 포인트' },
  ],
};

export const ALL_BLOCK_LABELS: Record<string, string> = (() => {
  const m: Record<string, string> = {
    result_metric: '바뀐 모습(글)',
    raw_text: '가져온 원문 · 내 말',
  };
  for (const list of Object.values(BLOCK_SPECS)) {
    for (const sp of list) m[sp.key] = sp.label;
  }
  return m;
})();

/** 나눌 수 있는 가장 짧은 원문. 서버의 card_split.TEXT_MIN 과 같아요 */
export const SPLIT_MIN = 80;
/** '전체 분리 · 정리하기'를 누르면 보내는 말 */
export const SPLIT_ASK = '가져온 원문 전체를 읽고 경험·프로젝트, 이력·자격, 내 관점·생각, 증빙·자료 네 종류로 빠짐없이 나눠 카드 초안으로 정리해 주세요. 원문에 없는 내용은 넣지 말고, 없는 종류는 만들지 마세요. 나눈 뒤에는 이어서 하면 좋을 다음 정리도 제안해 주세요.';
/** 카드 한 장만 정리할 때 보내는 말 */
export const TIDY_ASK = '가져온 원문(내 말)에서 확인되는 사실만 뽑아 오른쪽 경험 카드 초안으로 정리해 주세요. 없는 숫자는 넣지 말고, 모자란 핵심 1가지만 물어봐 주세요.';

export const DEFAULT_TITLES_SET = new Set(['', '새 경험', '새 이력', '새 관점', '새 자료', '새 소스']);
export const GALLERY_PAGE_SIZE = 24;

export function defaultTitleForKind(kind: SourceKind): string {
  return SOURCE_KIND_OPTIONS.find((o) => o.id === kind)?.defaultTitle || '새 경험';
}

export const QUICK_STARTERS: Record<SourceKind, string[]> = {
  experience: [
    '어디서부터 얘기할지 모르겠어요. 하나씩 물어봐 주세요.',
    '제가 맡은 범위부터 정리하고 싶어요.',
    '결과를 숫자로 말하기 어려워요. 어떻게 적을까요?',
  ],
  credential: ['학력이나 경력 한 줄을 정리해 주세요', '자격증이나 수상 내역을 추가하고 싶어요'],
  perspective: ['내가 일할 때 가장 중요하게 보는 기준을 정리해 보고 싶어요', '내 강점과 보완점을 대화로 정리해 주세요'],
  artifact: ['포트폴리오에 넣을 프로젝트 자료를 정리하고 싶어요'],
};
