import { questionSignals } from '../../utils/companyPoints.ts';

export type ReaderHint = { code: string; title: string; advice: string; start: number; end: number };

type ReaderInput = {
  text: string;
  question?: string;
  heading?: string;
  level?: '' | 'entry' | 'experienced';
  kind: 'cover' | 'resume';
  focus?: string;
  multiple?: boolean;
};

type Span = { text: string; start: number; end: number };

const HEADING = /^(?:#{1,6}\s+.+|\[[^\]\r\n]+\]|【[^】\r\n]+】|\*\*[^*]+\*\*)$/u;
const ITEM = /^(?:[-*•]\s+|\d+[.)]\s+|[①-⑳]\s*|(?:상황|과제|행동|결과|문제|해결|실패|배운 점|첫째|둘째|셋째)\s*[:：])/u;
const POSTING_DUTIES = /^(?:주요|담당)\s*업무\s*[:：]\s*\S/u;
const POSTING_REQUIREMENTS = /^(?:지원\s*자격|자격\s*요건|필수\s*요건|우대\s*(?:조건|사항))\s*[:：]\s*\S/u;
const OWN = /(?:^|\s)(?:저는|제가|저도|저의|제 역할|나는|내가|내 역할|본인은|본인 역할)(?=\s|[:：,]|$)/u;
const TEAM = /(?:^|\s)(?:(?:우리|저희|프로젝트)\s*팀|팀\s*전체|팀)(?:은|이|가|에서는)(?=\s)/u;
const TEAM_RESULT = /(?:(?:달성|수상|완료|선정|통과|수주|감소|증가|단축|개선)(?:했|하였|됐|되었)|줄였|늘렸|낮췄|높였|받았|마쳤)(?:습니다|고|으며|다)(?=[\s,.!?。！？]|$)/u;
const RESULT_DETAIL = /\d\s*(?:%|퍼센트|건|회|개|명|분|시간|일|원|배|점)|(?:목표|기준|기한|대회|수상|검수|납기|출시|배포|우승|오류|시간|비용|누락)/u;
const ROLE_QUESTION = /(?:본인|개인|자신|직접|맡은|담당|기여|역할)/u;
const CONCRETE_VERB = /(?:점검|기록|측정|분류|비교|대조|수정|기획|설계|개발|구현|작성|제작|검수|정리|조율|인터뷰|조사|검토|테스트|확인|수집|공유|연결|교체|실험|분석|배포|재현|삭제|추가|대응|제안|배정|요청|전달|표시|등록|안내|설명|통화)(?:했|하였|하며|하고|하여|한 뒤|하는|해\s)|(?:만들었|맡았|고쳤|나눴|바꿨|옮겼|그렸|세었|찾았|물었|묶었|살폈|의견을\s*냈)/u;
const OBJECT = /(?:^|\s)[\p{L}\p{N}]{2,24}(?:을|를|에서|에게)(?=\s)/u;
const OWN_ROLE = /(?:담당했|담당하였|책임졌|맡았|맡아|(?:역할|담당)\s*(?:[은는]\s*|[:：])|(?:담당자|책임자|팀장|실무자|리더)(?:였|이었|로서))/u;
const ABSTRACT = /(?:문제\s*해결|협업|소통|의사소통|리더십|도전\s*정신|도전|책임감|성실함|전문성|추진력|꼼꼼함|창의성|열정|성장\s*가능성|주도성|역량)/u;
const ABSTRACT_CLAIM = /(?:인재|사람)(?:라고\s*생각합니다|입니다|이며|으로\s*성장했습니다)|(?:역량|능력|책임감|열정|전문성)(?:을|를|이|은)?\s*(?:갖추었|갖췄|보유|있습니다|강합니다|뛰어납니다)|(?:저의|제)\s*(?:가장\s*큰\s*)?(?:강점|장점)(?:은|입니다)/u;
const BREADTH = /(?:활동|프로젝트|업무|직무|분야|분야의\s*일|과업|프로그램)(?:에|을|를|에서)?\s*(?:두루\s*|모두\s*|다양하게\s*)?(?:경험했|참여했|수행했|진행했|해\s*왔|했|하였)|(?:두루|다양하게|여러\s*분야를)\s*경험했/u;
const CLOSURE = /(?:이\s*(?:경험|배움|과정)을\s*(?:바탕으로|살려|통해)|앞으로도|앞으로|입사\s*후|기여하겠습니다|이어\s*가겠습니다|성장하겠습니다|직접\s*실천하겠습니다)/u;
const GENERIC_FOCUS = new Set(['지원', '핵심', '경험', '활동', '업무', '직무', '프로젝트', '성과', '강조', '중심', '관점', '역할', '구체적']);

function span(text: string, start: number, end: number): Span {
  const raw = text.slice(start, end);
  const left = raw.trimStart();
  const clean = left.trimEnd();
  start += raw.length - left.length;
  return { text: clean, start, end: start + clean.length };
}

function lines(text: string): Span[] {
  const result: Span[] = [];
  for (const match of text.matchAll(/[^\r\n]+/gu)) {
    const line = span(text, match.index!, match.index! + match[0].length);
    if (line.text) result.push(line);
  }
  return result;
}

function sentences(line: Span): Span[] {
  const result: Span[] = [];
  let start = 0;
  for (const match of line.text.matchAll(/[.!?。！？]+(?=\s|$)/gu)) {
    const end = match.index! + match[0].length;
    const part = span(line.text, start, end);
    result.push({ text: part.text, start: line.start + part.start, end: line.start + part.end });
    start = end;
  }
  const rest = span(line.text, start, line.text.length);
  if (rest.text) result.push({ text: rest.text, start: line.start + rest.start, end: line.start + rest.end });
  return result;
}

// 비교용 글만 정규화한다. 표시할 범위는 처음 받은 문자열의 UTF-16 위치를 그대로 쓴다.
function comparable(text: string): string {
  return text.normalize('NFKC').toLowerCase().replace(/[^\p{L}\p{N}]/gu, '');
}

function focusWords(text: string): Set<string> {
  const words = text.normalize('NFKC').toLowerCase().match(/[\p{L}\p{N}]+/gu) || [];
  return new Set(words.map(word => word.replace(/(?<=.{2})(?:에서|으로|부터|까지|에게|만을|을|를|은|는|이|가|도)$/u, ''))
    .filter(word => word.length >= 2 && !GENERIC_FOCUS.has(word)));
}

function hint(code: string, title: string, advice: string, { start, end }: Span): ReaderHint {
  return { code, title, advice, start, end };
}

function questionEcho(opening: Span, question: string): ReaderHint | null {
  if (!question || ITEM.test(opening.text)) return null;
  const prompt = comparable(question.replace(/^\s*(?:(?:문항|질문)\s*)?\d+\s*[.)：:]\s*/u, ''));
  const first = sentences(opening)[0];
  const firstKey = comparable(first.text);
  if (firstKey.length < 19 || first.text.split(/\s+/u).length < 5 || !prompt.startsWith(firstKey)) return null;
  return hint('question-echo', '첫 문장이 문항의 표현을 되풀이해요',
    '문항을 다시 설명하는 대신, 이 질문에 대한 내 답을 한 문장으로 먼저 적어 볼까요?', first);
}

function postingOpening(body: Span[], question: string): ReaderHint | null {
  if (/(?:공고|요건|자격).{0,24}(?:정리|요약|나열|제시)/u.test(question)) return null;
  const [duties, requirements] = body;
  if (!requirements || !POSTING_DUTIES.test(duties.text) || !POSTING_REQUIREMENTS.test(requirements.text)) return null;
  return hint('question-echo', '서두가 공고의 업무와 자격 항목으로 시작해요',
    '공고의 조건과 연결되는 내 경험 하나를 먼저 적어 볼까요?', duties);
}

function ownAction(sentence: string): boolean {
  if (OWN.test(sentence) && (OWN_ROLE.test(sentence) || CONCRETE_VERB.test(sentence))) return true;
  return !TEAM.test(sentence) && (OWN_ROLE.test(sentence) || (OBJECT.test(sentence) && CONCRETE_VERB.test(sentence)));
}

function activityList(opening: Span, focus: Set<string>): ReaderHint | null {
  if (!focus.size || ITEM.test(opening.text) || ownAction(opening.text)) return null;
  const first = sentences(opening)[0];
  if (!BREADTH.test(first.text)) return null;
  const pieces = first.text.split(/[,，·ㆍ;；]|\s+(?:및|그리고)\s+/u);
  if (pieces.length < 3) return null;
  const labels = pieces.map(part => focusWords(part.split(BREADTH, 1)[0]));
  if (labels.some(words => !words.size || words.size > 6)) return null;
  if (new Set(labels.map(words => [...words].sort().join(' '))).size < 3) return null;
  const related = labels.filter(words => [...words].some(word => focus.has(word))).length;
  if (related !== 1 || labels.length - related < 2) return null;
  return hint('opening-list', '첫 단락의 여러 활동 사이에 핵심이 묻혀요',
    '정한 초점과 가장 가까운 활동 하나를 먼저 꺼내고, 그때 직접 한 일이 무엇인지 적어 볼까요?', first);
}

function teamRole(body: Span[], input: ReaderInput, focus: Set<string>): ReaderHint | null {
  if (!focus.size && !ROLE_QUESTION.test(input.question || '')) return null;
  let collective: Span | null = null;
  for (const line of body) {
    for (const sentence of sentences(line)) {
      if (ownAction(sentence.text)) return null;
      if (!collective && TEAM.test(sentence.text) && TEAM_RESULT.test(sentence.text) && RESULT_DETAIL.test(sentence.text)) {
        collective = sentence;
      }
    }
  }
  if (!collective) return null;
  const advice = input.level === 'experienced'
    ? '그 결과에 이르기까지, 당시 맡은 범위에서 직접 결정하거나 바꾼 일이 있었나요?'
    : '그 결과에 이르기까지, 팀에서 내가 직접 맡아 한 일은 무엇이었나요?';
  return hint('team-role', '팀의 결과는 보이지만 내가 한 일은 잘 드러나지 않아요', advice, collective);
}

function abstractOpening(body: Span[], focus: Set<string>): ReaderHint | null {
  if (!focus.size || ITEM.test(body[0].text)) return null;
  const first = sentences(body[0])[0];
  if (!ABSTRACT.test(first.text) || !ABSTRACT_CLAIM.test(first.text)) return null;
  if (body.slice(0, 2).some(line => sentences(line).some(sentence => ownAction(sentence.text)))) return null;
  return hint('abstract-opening', '첫 문장의 강점을 보여 주는 행동이 아직 보이지 않아요',
    '정한 초점에서 이 강점을 보여 줄 만한, 직접 한 행동 하나를 첫 단락에 적어 볼까요?', first);
}

// 이미 쓴 문장에서 순서만 검토한다. 결과가 없으면 새 성과를 요구하지 않는다.
const CONTEXT = /(?:당시|그때|예전|처음|기존|과거|당초|맡기 전|도입 전|문제는|상황이었|어려움이 있|문제가 있|반복됐|반복되었|잦았|걸렸|필요했|쌓였|불편했|이어졌)/u;
const OBSERVED = /(?:줄었|줄어들었|짧아졌|사라졌|해소됐|감소했|단축됐|낮아졌|높아졌|채택됐|채택했|도입됐|재계약했|재발하지 않았|다시 발생하지 않았|할 수 있게 됐|할 수 있게 되었|줄였|단축했|낮췄|높였)(?:습니다|다)[.。]$/u;
const UNCERTAIN = /(?:희망|목표|기대|추정|예정|계획|예상|아마|불확실|모르|확인하지 못|확인할 수 없|확실하지|알 수 없|들었습|전해 들|덕분|때문|그 결과|따라서|그래서|인해|다면)/u;
const PRIOR_RESULT = /(?:됐|되었|달성|성공|받았|줄였|늘렸|감소|개선했|바뀌었|확정|없어졌|해결했|통과|재계약|합의|완료|알게|배웠|알았|나아졌|좋아졌)/u;

function lateEvidence(body: Span[], question: string): ReaderHint | null {
  // 분량, 강점 단어의 빈도, 결과 유무를 평가 점수로 쓰지 않는다.
  const topics = questionSignals(question);
  if (!topics.length || !topics.every(t => ['문제해결', '주요 프로젝트', '직무역량', '도전·목표'].includes(t))) return null;
  const parts: Span[] = [];
  for (const line of body) {
    for (const part of sentences(line)) {
      if (!/[.。]$/u.test(part.text)) return null;
      parts.push(part);
      if (parts.length === 10) break;
    }
    if (parts.length === 10) break;
  }
  if (parts.length < 4) return null;
  const start = parts.slice(0, 2);
  const later = parts.slice(2);
  if (start.some(x => UNCERTAIN.test(x.text) || OBSERVED.test(x.text) || PRIOR_RESULT.test(x.text))) return null;
  if (start.every(x => CONTEXT.test(x.text) && !ownAction(x.text) && !OWN.test(x.text))) {
    const action = later.find(x => OWN.test(x.text) && CONCRETE_VERB.test(x.text) && !UNCERTAIN.test(x.text));
    if (action) return hint('late-action', '배경을 설명한 뒤에 내가 한 일이 나와요',
      '이 문장부터 시작하면 내가 한 일이 더 또렷해질까요? 필요한 배경은 그 뒤에 붙여 보세요.', action);
  }
  if (!start.some(x => ownAction(x.text)) || start.some(x => TEAM.test(x.text))) return null;
  const observation = later.find(x => OBSERVED.test(x.text) && !UNCERTAIN.test(x.text)
    && !TEAM.test(x.text) && !CONTEXT.test(x.text));
  if (!observation) return null;
  return hint('late-result', '직접 한 일 뒤에 변화가 따로 나와요',
    '이 변화가 핵심이라면 내가 한 일 바로 뒤에 붙여 볼까요? 누가 어디까지 확인했는지는 남겨 주세요.', observation);
}

function repeatedEnding(body: Span[]): ReaderHint | null {
  const lastLine = sentences(body[body.length - 1]);
  const last = lastLine[lastLine.length - 1];
  if (!CLOSURE.test(last.text)) return null;
  const lastKey = comparable(last.text);
  if (lastKey.length < 14) return null;
  const previousLine = body.length > 1 ? sentences(body[body.length - 2]) : [];
  const previous = lastLine[lastLine.length - 2] || previousLine[previousLine.length - 1];
  if (!previous || comparable(previous.text) !== lastKey) return null;
  return hint('repeated-ending', '마지막에 같은 말을 한 번 더 했어요',
    '두 문장 중 하나만 남겨도 마무리가 이어지는지 읽어 볼까요?', last);
}

function resumeDuplicate(body: Span[]): ReaderHint | null {
  const [top, next] = body;
  if (!top || !next || ITEM.test(top.text) || ITEM.test(next.text)) return null;
  const headline = top.text.replace(/^(?:제목|헤드라인)\s*[:：]\s*/u, '');
  if (headline === top.text && /[.!?。！？]$/u.test(headline)) return null;
  const label = next.text.match(/^(?:소개|요약|한\s*줄\s*소개)\s*[:：]\s*/u)?.[0].length || 0;
  const summary = next.text.slice(label);
  const key = comparable(headline);
  if (key.length < 7 || (summary === headline && HEADING.test(headline))) return null;
  if (comparable(summary) !== key && comparable(summary.replace(/(?:입니다|였습니다)\s*[.!。]?$/u, '')) !== key) return null;
  return hint('resume-duplicate', '제목과 요약이 같은 내용을 전해요',
    '제목은 두고, 요약에는 제목에서 알 수 없는 맡은 일 하나를 적어 볼까요?',
    { text: summary, start: next.start + label, end: next.end });
}

export function readerHint(input: ReaderInput): ReaderHint | null {
  const body = lines(input.text);
  if (!body.length) return null;
  if (input.kind === 'resume') {
    // 편집 화면에는 제목과 소개가 별개다. 여러 줄 제목의 둘째 줄을 소개로 짐작하지 않는다.
    if (input.heading === undefined) return resumeDuplicate(body);
    const title = span(input.heading, 0, input.heading.length);
    return title.text ? resumeDuplicate([title, body[0]]) : null;
  }

  // 독립된 머리말은 본문에서 빼고, 번호나 항목명이 있는 구조는 여러 요구에 답하는 글로 본다.
  const prose = HEADING.test(body[0].text) ? body.slice(1) : body;
  if (!prose.length) return null;
  const focus = focusWords(input.focus || '');
  const question = input.question || '';
  const echo = questionEcho(prose[0], question);
  if (echo) return echo;
  const requirements = question.match(/(?:^|\s)(?:[①-⑳]|\d+[.)](?=\s))/gu);
  const structured = input.multiple || (requirements && requirements.length > 1) || prose.some(line => ITEM.test(line.text));
  if (structured) return null;
  return postingOpening(prose, question)
    || activityList(prose[0], focus)
    || teamRole(prose, input, focus)
    || abstractOpening(prose, focus)
    || repeatedEnding(prose)
    || lateEvidence(prose, question);
}
