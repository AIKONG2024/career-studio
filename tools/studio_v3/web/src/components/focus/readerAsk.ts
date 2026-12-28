import type { ApplicationLevel } from '../../types';
import { questionSignals } from '../../utils/companyPoints.ts';

type Mode = 'cover' | 'resume' | 'portfolio';
type Content = { doc: Mode; level?: ApplicationLevel; hasMaterial: boolean; hasText: boolean; question?: string };

export function readerAsk({doc, level, hasMaterial, hasText, question = ''}: Content) {
  const cover = doc === 'cover';
  const resume = doc === 'resume';
  const intent = level === 'entry' ? '내가 직접 해 본 일과 그 과정에서 알게 된 점' :
    level === 'experienced' ? '내가 맡은 범위와 확인한 변화' : '내가 직접 한 일과 그 결과';
  const evidence = intent + (level === 'entry' ? '을' : '를');
  const ask = (what: string) => '답변만\n' + what + ' 본문은 고치지 말고, 기록에 없는 사실이나 숫자를 보태지 마세요.';

  if (!hasText && !hasMaterial) return {
    title: '무엇부터 떠올려 볼까요?',
    lead: level === 'experienced' ? '맡은 일 가운데 스스로 방법을 고른 순간이 있었나요?' :
      level === 'entry' ? '실습이나 팀 활동에서 직접 해 본 일부터 떠올려 보세요.' :
      '처음엔 잘 풀리지 않아 내가 방법을 바꾼 일이 있나요?',
    primary: '첫 질문 받기',
    message: ask('이 공고' + (cover ? '와 문항' : '') + '에 맞는 경험을 떠올리도록 쉬운 질문 하나만 해 주세요. 예시 답이나 예상 경력은 적지 마세요.'),
  };
  if (!hasText) return {
    title: '어떤 장면이 가장 잘 맞을까요?',
    lead: evidence + ' 구체적으로 말할 수 있는 장면이면 좋아요.',
    primary: '경험에서 실마리 찾기',
    message: ask('선택한 기록에서 ' + (cover ? '문항에 답할' : '직무에 맞는') +
      ' 장면을 하나만 짚고 왜 맞는지 설명해 주세요. 근거가 부족하면 그 부분을 질문 하나로 돌려 주세요.'),
  };
  if (cover) {
    const signals = questionSignals(question);
    const view = signals.length > 1
      ? '문항에 담긴 여러 물음에 빠짐없이 답했는지'
      : signals.includes('지원동기') ? '왜 이 일을 고르게 됐는지'
      : signals.includes('입사 후 계획') ? '무엇을 해 보고 싶고 어떤 근거가 있는지'
      : signals.includes('직무전환') ? '일을 바꾸려는 이유와 새 직무에 쓸 경험이 보이는지'
      : signals.includes('실패·약점') ? '무엇이 어긋났고 어디까지 직접 해 봤는지'
      : signals.includes('협업·갈등') ? '함께 한 일에서 내 역할이 구분되는지'
      : '';
    if (view) return {
      title: '처음 읽으면 무엇이 남을까요?',
      lead: '첫 두 문장과 본문을 비교해 ' + view + ' 살펴봐요.',
      primary: '첫인상 확인하기',
      message: ask('첫인상을 확인해 주세요. 문항과 지금 본문만 읽고 ' + view +
        ' 살펴 주세요. 문항에서 실제로 물은 내용별로 글에서 읽히는 답을 짧게 짚어 주세요. ' +
        '빠진 답이나 뜻이 모호한 대목이 있으면 가장 중요한 것 하나만 짚고, 분량이나 성과를 억지로 늘리라고 하지 마세요.'),
    };
  }
  const where = cover ? '지금 자소서 본문' : resume ? '지금 이력서의 첫 부분' : '포트폴리오 첫 프로젝트';
  return {
    title: '처음 읽으면 무엇이 남을까요?',
    lead: (cover ? '이 문항과 본문' : resume ? '제목·요약과 첫 경험의 설명' : '첫 프로젝트의 글') +
      '만 읽고 ' + (level === 'experienced' ? '맡은 범위와 확인한 변화' : level === 'entry' ? '직접 시도하고 배운 점' : '직접 한 일과 그 결과') +
      (level === 'entry' ? '이' : '가') + ' 보이는지 확인해요.',
    primary: '첫인상 확인하기',
    message: ask('첫인상을 확인해 주세요. ' + where + '만 읽은 사람이 알아낼 수 있는 ' + evidence +
      ' 한 문장으로 말해 주세요. 근거로 본 구절을 짧게 짚고' +
      (cover ? ' 문항에서 답하지 않은 물음이나' : '') +
      ' 뜻을 파악하기 어려운 곳이 있으면 가장 중요한 한 군데만 알려 주세요. 충분히 전해지면 그대로 두고, 짧다는 이유로 늘리라고 하지 마세요.'),
  };
}

export function exampleAsk(mode: 'resume' | 'portfolio') {
  const name = mode === 'resume' ? '이력서' : '포트폴리오';
  return '고른 구성으로 ' + name + ' 초안을 제안해 주세요. 제가 직접 한 일과 확인된 내용만 쓰고, 팀이 한 일은 구분해 주세요.';
}

export function draftAsk(mode: 'resume' | 'portfolio') {
  return mode === 'resume'
    ? '지원 직무에 가장 잘 맞는 경험이 먼저 보이게 이력서 초안을 제안해 주세요. 내가 맡은 일과 확인된 변화가 읽히도록 해 주세요. 제목과 요약을 반복하지 말고, 관련이 약한 경험까지 모두 요약에 넣지 마세요.'
    : '대표 프로젝트부터 문제, 내가 한 선택과 근거, 실제 결과가 읽히게 포트폴리오 초안을 제안해 주세요. 기록에 없는 이미지를 봤다고 하지 마세요.';
}
