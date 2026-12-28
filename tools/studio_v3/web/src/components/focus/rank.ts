import type { SourceItem } from '../../types';

export type Level = '' | 'entry' | 'experienced';
export type Candidate = { id: string; reason: string; excerpt: string; question: string; terms: string[] };

type RankContext = {
  role: string;
  posting: string;
  question: string;
  focus: string;
  level: Level;
  usedIds?: string[];
};

const FOCUS = 8, QUESTION = 4, ROLE = 2, POSTING = 1;
const FIELD_LIMIT = 12_000;
const HIDDEN = '[…]';
const WORD = /[가-힣]+|[A-Za-z][A-Za-z+#]*(?:[._-][A-Za-z][A-Za-z+#]*)*/g;
const STOP = new Set((
  '경험 사례 일화 장면 예시 활동 사건 에피소드 프로젝트 내용 상황 과정 당시 이전 이후 해당 대한 관련 통한 위한 ' +
  '본인 자신 자신이 저의 나는 저는 제가 나의 직접 스스로 가장 실제 구체 구체적 중심 바탕 중심으로 적어 ' +
  '작성해주세요 설명해주세요 서술해주세요 작성 설명 서술 기술 피력 알려주세요 말해주세요 무엇 어떻게 ' +
  '어떤 어떠한 어느 무엇인지 말해 기재 바랍니다 주세요 주십시오 작성해 적어주세요 보여 나타난 드러난 ' +
  '제시 소개 제시해 소개해 이유 결과 성과 배운 느낀 역할 행동 책임 역량 능력 강점 장점 약점 단점 문제 해결 ' +
  '지원 지원자 지원동기 지원서 회사 우리회사 당사 입사 기여 목표 본보기 기억 인상 중요 소중 대표 자신의 ' +
  '업무 담당 직무 신입 경력 실무 우대 필수 공고 채용 요건 조건 자격 보유 가능 가능자 인재 모집 근무 ' +
  '이상 이하 전형 지원하기 혜택 복리후생 급여 기간 경력자 협업능력 커뮤니케이션 경험자 우수상 대상 수상 수료 ' +
  '업적 참여 총괄 수행 진행 완료 성공 우수 탁월 우수한 팀원 팀장 동료 부서로 함께 통해 대하여 또한 그리고 ' +
  '또는 각각 서로 기타 다음 두가지 두세가지 이내 공백 글자 만큼 하나 한가지 가지 다수 여러 복수 포함 요구 ' +
  '이루어 얻은 싶은 입사후 지원한 선택한 진로 가치관 성장 성장과정 말씀 말씀해 적으시오 적으세요 쓰시오 쓰세요 ' +
  '말해주세요 검토바랍니다 이루었던 겪었던 해본 했던 해온 이를 해당하는 관해서 자신만 상세히 근거 일한 ' +
  '발휘 발휘한 발휘할 발휘했던 서술하시오 설명하시오 작성하시오 기술하시오 서술하세요 설명하세요 작성하세요 기술하세요 ' +
  '있었던 있던 있는 있었던 있습니까 무엇인가요 무엇이었나요 하세요 하시오 해주세요 간결하게 작성 바랍니다 ' +
  '좋은 나쁜 소중한 적절한 인상적인 의미있는 의미 의미있던 기억나는 떠오르는 과제 과업 배경 계기 방법 초기 이후 ' +
  '다시 시도 시도한 겪고 겪은 하면서 하였는지 느꼈는지 했는지 보였는지 사용한 어떻게든 맡은 의견 구성원 ' +
  'the and for with from that this using skills skill experience preferred required role job work'
).split(' '));
const BROAD = new Set('데이터 고객 품질 안전 운영 개발 관리 분석 설계 개선 협업 소통 구성 서비스 시스템 팀 자료 문서 성과 계획 교육 회의 프로젝트 업무 기준'.split(' '));
const CONCRETE_ACTION = new Set((
  '분류 집계 대조 비교 검색 추적 측정 관측 기록 관찰 인터뷰 설문 시연 시뮬레이션 실험 재현 검수 검증 검사 점검 교정 ' +
  '작성 재작성 수정 교체 구현 제작 생성 자동화 테스트 배포 삭제 제거 추가 이전 이관 수리 수집 전수 표준화 문서화 ' +
  '재구성 재배치 시각화 도식화 도출 분석 설계 정리 입력 통합 연결 변환 인계 안내 상담 응대 설명 교육 지도 가르침 ' +
  '조율 중재 협의 설득 요청 전달 공유 분담 배정 위임 합의 제안 도입 적용 설정 분리 병합 병행 우회 개선 개발 관리 운영 ' +
  '선별 선정 선택 결정 계산 산출 추정 평가 검토 고려 대응 확인 접수 처리 보완 훈련 시운전 최적화 온보딩 손질 재고조사 발주 진열 ' +
  '스캔 태깅 번역 반영 호출 삽입 추출 교차검증 코딩 진단 처치 소독 조제 세척 채집 재배 가공 포장 발송'
).split(' '));
const GENERAL_ACTION = new Set('개선 개발 관리 운영 수행 진행 담당 지원 참여 정리 확인 적용 처리 완료 교육 분석 설계 제공 검토 고려 대응'.split(' '));
const NATIVE_ACTION = /^(?:만들|만든|고쳤|고치|바꿨|바꾸|바꾼|바꿔|나눴|나누|나눈|나눠|줄였|줄이|늘렸|늘리|낮추|낮춘|낮췄|붙였|붙이|달았|달아|뽑았|뽑아|옮겼|옮기|옮긴|적었|적어|써서|썼|그렸|그려|읽었|읽고|찾았|찾아|찾는|골랐|골라|묶었|묶어|맞췄|맞추|채웠|채우|물었|물어|들었|들어본|받았|받아|닦았|걸었|걸어|세웠|세우|세운|열었|열어|붙인|막았|막아)/;
const CHANGE = /(?:줄었|줄어들|늘었|높아졌|낮아졌|짧아졌|빨라졌|사라졌|줄어든|없어졌|낮아짐|향상|단축|감소|증가|회복|채택|정착|통과|재발하지|재개|넘길 수 있|할 수 있게|하게 됐|하게 되|지 않게 됐|바뀌었|달라졌)/u;
const DECISION = /(?:선택|판단|결정|비교|대신|때문|위해|고려|기준으로|하기로|고르|골랐|피하려)/u;
const SELF = /(?:^|\s)(?:제가|저는|저도|내가|나는|본인이|본인은)(?=\s|$)/u;
const OWNERSHIP = /(?:직접|혼자서|주도(?:했|하|해|한)|책임지고|맡아서|맡았|전담)/u;
const OTHER = /(?:^|\s)(?:팀(?:장|원들?|전체)?|동료들?|상사|조교|지도교수|담당자|고객|회사|우리)(?:이|가|은|는)(?=\s|$)/u;
const NO_ACTION = /(?:할 예정|할 계획|하려고 (?:합니다|했습니다)|하고 싶|할 수 있(?:는|어야)|필요합니다|우대합니다|지원자격|모집합니다|하지 않|하지 못|맡지 않|한 일[은이] 없|할 것입니다)/u;

// 질문의 행동 표현을 실제 장면에서 확인할 수 있는 표현에 연결한다.
const BEHAVIORS = [
  ['협업 협력 소통 의사소통 팀워크 커뮤니케이션', '협업 협의 조율 합의 공유 인계 인수인계 분담 공동작업 회고'],
  ['갈등 의견차 중재 대립 이견', '갈등 이견 의견차 반대 중재 합의 상충'],
  ['리더십 주도 책임 이끌', '주도 분담 배정 위임 의사결정 총괄'],
  ['설득 의견조율', '설득 반대 합의 제안 시연 비교표'],
  ['실패 실수 좌절 난관 극복 어려움', '실패 실수 좌절 난관 극복 반려 반송 누락 오작동 오분류 재발 지연 오류 불합격 중단'],
  ['도전 새로운 처음', '도전 처음 미경험 낯선 시도 실험 가설 검증'],
  ['개선 혁신 효율 최적화 자동화', '개선 효율 최적화 자동화 단축 정착 표준화 병목 재작업 중복 시각화'],
  ['분석 데이터 검증', '분석 검증 추적 대조 가설 표본 집계 교차검증 재현 실험'],
  ['고객 이용자 사용자 민원', '고객 이용자 사용자 민원 상담 문의 불만 요구사항 현장응대'],
  ['안전 사고 위험 예방', '안전 사고 위험 예방 보호구 안전수칙 잠금장치 위험요소 유해물질'],
  ['학습 적응 배움', '학습 적응 독학 연습 실습 피드백'],
].map(([prompt, evidence]) => ({ prompt: prompt.split(' '), evidence: new Set(evidence.split(' ')) }));

const NATIVE_NUMBER = '(?:스물|스무|서른|마흔|쉰|예순|일흔|여든|아흔|열)?(?:한|두|세|네|다섯|여섯|일곱|여덟|아홉|하나|둘|셋|넷)|스물|스무|서른|마흔|쉰|예순|일흔|여든|아흔|열';
const SINO_NUMBER = '[영공일이삼사오육칠팔구십백천만억조]+(?:[ \\t]+[영공일이삼사오육칠팔구십백천만억조]+){0,5}';
const UNIT = '(?:퍼센트|프로|킬로그램|그램|밀리미터|센티미터|킬로미터|미터|개월|시간|천원|만원|억원|조원|단계|등급|가지|차례|자리|분기|학년|배|회|명|건|개|번|일|원|월|년|주|분|초|점|위|등|대|병|줄|쌍|채|곳|층|호|단|칸|쪽|장|종|표|세|차|[%‰％])';
const NUMBER_BOUNDARY = '(?=$|[^가-힣]|(?:이었|였|이라고|이라면|입니다|이며|으로|부터|까지|에서|이나|씩|과|와|을|를|은|는|이|가|의|에|로|도|만))';
const WRITTEN_NUMBER = new RegExp(
  `(?<![\\p{L}])(?:(?:${NATIVE_NUMBER})|${SINO_NUMBER})(?:[ \\t]*점[ \\t]*[영공일이삼사오육칠팔구]+)?(?:[ \\t]*(?:여|가량))?[ \\t]*${UNIT}${NUMBER_BOUNDARY}`,
  'gu',
);
const STANDALONE_NUMBER = new RegExp(
  `(?<![가-힣])(?:[영공일이삼사오육칠팔구]?[십백천만억조][영공일이삼사오육칠팔구십백천만억조]*|둘|셋|넷|스물|스무|서른|마흔|쉰|예순|일흔|여든|아흔|다섯|여섯|일곱|여덟|아홉)(?:여|가량)?${NUMBER_BOUNDARY}`,
  'gu',
);
const ATTACHED_NUMBER = /(?<![영공일이삼사오육칠팔구십백천만억조])[영공일이삼사오육칠팔구십백천만억조]{2,}(?:점[영공일이삼사오육칠팔구]+)?(?:퍼센트|만원|억원|조원|[%‰％])/gu;
const HANJA_NUMBER = /[〇零一二三四五六七八九十百千萬億兆壹貳參肆伍陸柒捌玖拾佰仟]+/gu;
const DIGITS = /(?<![A-Za-z+#_-])[A-Za-z+#_-]*[+−~-]?\p{N}+(?:[.,:/~–-]\p{N}+)*(?:[A-Za-z\p{N}_]+)?/gu;
const ENGLISH_NUMBER = /\b(?:zero|one|two|three|four|five|six|seven|eight|nine|ten|eleven|twelve|thirteen|fourteen|fifteen|sixteen|seventeen|eighteen|nineteen|twenty|thirty|forty|fifty|sixty|seventy|eighty|ninety|hundred|thousand|million|billion|trillion|percent(?:age)?)\b/giu;
const SYMBOLS = /[‰‱%₩$€¥]|퍼센트|퍼센티지|백분율/gu;

function sample(raw: string) {
  if (raw.length <= FIELD_LIMIT) return raw;
  const head = raw.slice(0, FIELD_LIMIT / 2).replace(/\S+$/, '');
  const tail = raw.slice(-FIELD_LIMIT / 2).replace(/^\S+/, '');
  return `${head}\n${tail}`;
}

function safeText(raw: string, privateValues: string[] = []) {
  let text = sample(raw).replace(/\p{Nl}/gu, HIDDEN).normalize('NFKC')
    .replace(/[^\S\n]+/g, ' ').replace(/[\u200B-\u200D\u2060\uFEFF]/g, '');
  for (const value of privateValues) text = text.split(value).join(HIDDEN);
  return text.replace(/(?:https?:\/\/|www\.)\S+|(?<![\w.+-])[\w.+-]+@[\w.-]+\.[a-z]+/gi, HIDDEN)
    .replace(WRITTEN_NUMBER, HIDDEN).replace(ATTACHED_NUMBER, HIDDEN).replace(STANDALONE_NUMBER, HIDDEN)
    .replace(HANJA_NUMBER, HIDDEN).replace(DIGITS, HIDDEN).replace(/\p{N}+/gu, HIDDEN)
    .replace(ENGLISH_NUMBER, HIDDEN).replace(SYMBOLS, HIDDEN)
    .replace(/(?:\[…\][ \t.,~–-]*)+\[…\]/g, HIDDEN);
}

function privateNumbers(source: SourceItem) {
  return (source.numbers ?? [])
    .filter(row => row.checked !== '확인됨' || /비공개|쓰지|금지|제외/.test(row.public))
    .map(row => row.value.normalize('NFKC').replace(/\s+/g, ' ').trim())
    .filter(value => value && safeText(value) !== HIDDEN)
    .sort((a, b) => b.length - a.length);
}

const PARTICLE = /(?:으로부터|에게서|에서부터|이라도|으로는|에서는|에게는|으로서|에서|에게|으로|까지|부터|처럼|이라|이며|이랑|이나|하고|마다|보다|에는|에도|로서|와의|과의|은|는|이|가|을|를|의|에|로|과|와|도|만|나)$/;
const VERB_END = /(?:하겠습니다|하였습니다|했습니다|하셨습니다|했었습니다|하였으며|하였고|했습니다만|했으며|했지만|했어요|했기에|했던|하였다|했다|했고|해서|하며|하는|하면|하면서|하려고|하던|하여|합니다|됩니다|됐습니다|됐어요|되었으며|되었다|됐다|되었고|됐고|됐던|되는|되면서|되는지)$/;

function wordKey(raw: string) {
  if (!/^[가-힣]/.test(raw)) return raw.toLowerCase();
  const bare = raw.replace(PARTICLE, '');
  const verb = raw.replace(VERB_END, '').replace(/(?:하기|해본|해봤던|해보았던)$/, '');
  if (verb !== raw && verb.length >= 2) return verb;
  const shortVerb = raw.slice(0, -1);
  if (raw.length > 2 && /[한해함된]$/.test(raw) && (CONCRETE_ACTION.has(shortVerb) || STOP.has(shortVerb))) return shortVerb;
  return bare.length >= 2 ? bare : raw;
}

type Word = { key: string; raw: string; at: number };

function words(text: string): Word[] {
  const out: Word[] = [];
  for (const match of text.matchAll(WORD)) {
    const raw = match[0], key = wordKey(raw);
    if (key.length >= 2 && key.length <= 24) out.push({ key, raw, at: match.index });
  }
  return out;
}

function topics(text: string, limit: number) {
  const keys = new Set<string>();
  for (const { key } of words(safeText(text))) {
    if (STOP.has(key) || NATIVE_ACTION.test(key)) continue;
    keys.add(key);
    if (keys.size >= limit) break;
  }
  return keys;
}

function queryFor(context: RankContext) {
  const focus = topics(context.focus, 24);
  const question = topics(context.question, 36);
  const role = topics(context.role, 24);
  const posting = topics(context.posting, 120);
  const terms = new Map<string, number>();
  for (const [keys, origin] of [[focus, FOCUS], [question, QUESTION], [role, ROLE], [posting, POSTING]] as const) {
    for (const key of keys) terms.set(key, (terms.get(key) ?? 0) | origin);
  }
  const behaviors = BEHAVIORS.map(group => ({
    ...group,
    origin: group.prompt.reduce((origins, term) => origins | ((terms.get(term) ?? 0) & (QUESTION | FOCUS)), 0),
  })).filter(group => group.origin);
  const scoped = (keys: Set<string>, origin: number) =>
    [...keys].some(term => !BROAD.has(term)) || behaviors.some(group => group.origin & origin);
  const required = scoped(question, QUESTION) ? QUESTION : scoped(focus, FOCUS) ? FOCUS : 0;
  const subject = new Set([...(required === QUESTION ? question : required === FOCUS ? focus : [])].filter(term => (
    !BROAD.has(term) && !CONCRETE_ACTION.has(term) && !behaviors.some(group => group.prompt.includes(term))
  )));
  return {
    terms, behaviors, required, subject,
    broadPrompt: /경험|사례|장면|일화|강점|장점|성취|성과/.test(context.question),
  };
}

type Query = ReturnType<typeof queryFor>;
type Hit = { word: Word; weight: number; origin: number; inferred: boolean; action: boolean };

function matchWords(input: Word[], query: Query, action: boolean) {
  const hits = new Map<string, Hit>();
  for (const word of input) {
    const direct = query.terms.get(word.key) ?? 0;
    let inferred = 0;
    for (const group of query.behaviors) {
      if (group.evidence.has(word.key)) inferred |= group.origin;
    }
    if (!(direct | inferred) || STOP.has(word.key)) continue;
    const origin = direct | inferred;
    const priority = origin & FOCUS ? 8 : origin & QUESTION ? 7 : origin & ROLE ? 5 : 3;
    const synonym = !(direct & (origin & FOCUS ? FOCUS : origin & QUESTION ? QUESTION : origin & ROLE ? ROLE : POSTING));
    const weight = priority - Number(synonym) - (action ? 0 : 2) - Number(BROAD.has(word.key));
    if (!hits.has(word.key)) hits.set(word.key, { word, weight, origin, inferred: synonym, action });
  }
  return [...hits.values()].sort((a, b) => b.weight - a.weight);
}

function passages(raw: string, privateValues: string[]) {
  const sentences = safeText(raw, privateValues).split(/\n+|[!?。！？]+|(?<=\.) +/u);
  return [...new Set(sentences.flatMap(sentence => {
    // 띄어쓰기 없는 붙여넣기나 문장 구분이 없는 덩어리가 장면이 되지 않도록 제한한다.
    const text = sentence.trim();
    return text.length <= 360 ? [text] : (text.replace(/(?<!\S)\S{361,}/gu, ' ').match(/.{1,360}(?: |$)/gu) ?? []);
  }).map(text => text.trim()).filter(Boolean))];
}

function ownPassage(text: string) {
  const otherAt = text.search(OTHER);
  if (otherAt < 0) return text;
  const after = text.slice(otherAt);
  const selfAt = after.search(SELF);
  if (selfAt >= 0) return after.slice(selfAt).trim();
  const before = text.slice(0, otherAt).trim();
  return SELF.test(before) ? before : '';
}

function actionIn(raw: string, explicitField: boolean) {
  const text = ownPassage(raw);
  if (!text || NO_ACTION.test(text) || (!explicitField && !SELF.test(text) && !OWNERSHIP.test(text))) return null;
  const tokens = words(text);
  const actions = tokens.filter(({ key, raw }) => NATIVE_ACTION.test(key) || (CONCRETE_ACTION.has(key)
    && (raw === key || raw.replace(PARTICLE, '') !== key || raw.endsWith('하고'))));
  const objects = new Set(tokens.map(word => word.key).filter(key => (
    !STOP.has(key) && !BROAD.has(key) && !CONCRETE_ACTION.has(key) && !NATIVE_ACTION.test(key)
    && !/^(?:직접|함께|새로|처음|실제로|다시|매우|추가로|주도|전담|맡|구체|관련|다양|적극|열심|성공적|효율적|체계적|했습니다|있었습니다|했습니다만|이루었습니다)/.test(key)
  )));
  if (!actions.length || objects.size < 1) return null;
  const specificAction = actions.find(word => !GENERAL_ACTION.has(word.key));
  if (!specificAction && objects.size < 2) return null;
  return {
    text, tokens, action: specificAction ?? actions[0], objects,
    owned: SELF.test(text) || OWNERSHIP.test(text),
  };
}

function excerptAround(text: string, action: Word, anchor?: Word) {
  if (text.length <= 90) return text;
  const startOfAction = action.at;
  const startOfAnchor = anchor?.at ?? startOfAction;
  const pivot = Math.abs(startOfAction - startOfAnchor) < 63
    ? Math.min(startOfAction, startOfAnchor)
    : startOfAction;
  let start = Math.max(0, Math.min(text.length - 87, pivot - 22));
  const end = Math.min(text.length, start + 88);
  const firstSpace = text.indexOf(' ', start);
  if (start > 0 && firstSpace >= 0 && firstSpace < pivot) start = firstSpace + 1;
  const lastSpace = text.lastIndexOf(' ', end);
  const finish = end < text.length && lastSpace > Math.max(start + 48, startOfAction + action.raw.length) ? lastSpace : end;
  return `${start ? '…' : ''}${text.slice(start, finish).trim()}${finish < text.length ? '…' : ''}`;
}

function evidenceFor(source: SourceItem, query: Query, context: RankContext) {
  const block = source.blocks ?? {};
  const privateValues = privateNumbers(source);
  const read = (raw: string | undefined) => passages(raw ?? '', privateValues);
  const decisions = read(block.decision);
  const results = read(block.result_qual || block.result_metric);
  const supportByTopic = new Map<string, Hit[]>();
  for (const text of [...read(block.context), ...decisions, ...results]) {
    const tokens = words(text);
    const hits = matchWords(tokens, query, false).slice(0, 4);
    if (!hits.length) continue;
    for (const { key } of tokens) {
      const previous = supportByTopic.get(key) ?? [];
      supportByTopic.set(key, [...new Map([...previous, ...hits].map(hit => [hit.word.key, hit])).values()]
        .sort((a, b) => b.weight - a.weight).slice(0, 4));
    }
  }
  const hasDecision = decisions.some(text => DECISION.test(text) && words(text).length >= 3);
  const hasChange = results.some(text => !text.includes(HIDDEN) && CHANGE.test(text)
    && !/우수상|수상|최우수/.test(text) && words(text).length >= 2);
  const hasRole = read(block.role).some(text => words(text).some(word => !STOP.has(word.key)));
  const fields = [
    ...read(block.action).map(text => ({ text, explicit: source.kind === 'experience' })),
    ...read(block.story || block.detail || block.summary).map(text => ({ text, explicit: false })),
  ];
  let best: { candidate: Candidate; score: number } | undefined;

  for (const field of fields) {
    const scene = actionIn(field.text, field.explicit);
    if (!scene) continue;
    const direct = matchWords(scene.tokens, query, true);
    const directKeys = new Set(direct.map(hit => hit.word.key));
    const support = new Map<string, Hit>();
    for (const object of scene.objects) {
      for (const hit of supportByTopic.get(object) ?? []) {
        if (!directKeys.has(hit.word.key)) support.set(hit.word.key, hit);
      }
    }
    const hits = [...direct, ...support.values()]
      .sort((a, b) => b.weight - a.weight || Number(b.action) - Number(a.action));
    const substantive = hits.filter(hit => !BROAD.has(hit.word.key) || hit.inferred);
    const subject = substantive.filter(hit => query.subject.has(hit.word.key));
    const prompt = query.subject.size ? subject.length > 0 : substantive.some(hit => hit.origin & query.required);
    const role = substantive.some(hit => hit.action && (hit.origin & ROLE));
    const posting = substantive.filter(hit => hit.action && (hit.origin & POSTING));
    const relevant = query.required ? prompt : role || posting.length >= 2
      || (posting.length === 1 && posting[0].word.key.length >= 3 && (hasDecision || hasChange || scene.owned))
      || (query.broadPrompt && query.terms.size === 0 && (hasDecision || hasChange));
    if (!relevant) continue;

    const displayHits = (substantive.length ? [...subject, ...substantive.filter(hit => !query.subject.has(hit.word.key))] : hits)
      .filter(hit => hit.word.key.length <= 16).slice(0, 4);
    const anchor = displayHits[0];
    const terms = displayHits.map(({ word }) => word.raw.slice(0, word.key.length));
    const reason = anchor
      ? `‘${terms[0]}’ ${anchor.action ? '관련 행동이 구체적이에요.' : '장면에서 직접 한 일이 보여요.'}`
      : hasChange ? '직접 한 행동과 그 뒤 바뀐 모습이 보여요.' : '직접 한 행동과 방법을 고른 이유가 보여요.';
    const asksWhy = /(?:왜|선택.*이유|판단.*근거|의사결정)/.test(context.question);
    const needsRole = !scene.owned && !hasRole && /(?:본인|자신|나의|내가).{0,12}(?:역할|기여|책임)/.test(context.question);
    const question = asksWhy && !hasDecision ? '그 방법을 고른 이유는 무엇인가요?'
      : needsRole ? '이 장면에서 본인이 맡은 범위는 어디까지였나요?'
      : !hasChange ? '그 행동 뒤 무엇이 달라졌나요?'
      : context.level === 'experienced' && !hasDecision ? '그때 선택을 가른 기준은 무엇이었나요?' : '';
    const score = hits.slice(0, 4).reduce((sum, hit) => sum + hit.weight, 0)
      + (hasChange ? 3 : 0) + (hasDecision ? 2 : 0)
      + (scene.owned ? (context.level === 'experienced' ? 4 : 2) : Number(hasRole))
      + Math.min(2, scene.objects.size - 1);
    if (!best || score > best.score) best = {
      candidate: { id: source.id, reason, excerpt: excerptAround(scene.text, scene.action, anchor?.action ? anchor.word : undefined), question, terms },
      score,
    };
  }
  return best;
}

export function rankCandidates(sources: SourceItem[], context: RankContext): Candidate[] {
  const query = queryFor(context);
  if (!query.terms.size && !query.broadPrompt) return [];
  const used = new Set(context.usedIds);
  const ranked: { candidate: Candidate; score: number }[] = [];
  for (const source of sources) {
    if (source.kind === 'artifact') continue;
    const item = evidenceFor(source, query, context);
    if (item) ranked.push({ ...item, score: item.score - (used.has(source.id) ? 8 : 0) });
  }
  return ranked.sort((a, b) => b.score - a.score).slice(0, 3).map(item => item.candidate);
}

const EXAMPLE = '(?:경험(?!자)|사례|일화|장면|에피소드|프로젝트|활동|사건|예시)';
const AMOUNT = '(?:[2-9]\\d*|[1-9]\\d+|두세|두|둘|세|셋|네|넷|다섯|여섯|일곱|여덟|아홉|열|여러|몇|복수|다수)';
const COUNTER = '(?:가지|개|건|편|차례|종)';
const SEVERAL = new RegExp(
  `(?<![가-힣\\w])(?:${AMOUNT}[ \\t]*${COUNTER}?(?:[ \\t]*이상)?(?:의)?[ \\t]*${EXAMPLE}|(?:(?:서로|각기|각각)[ \\t]*)?다른[ \\t]*(?:[가-힣]+[ \\t]+){0,2}${EXAMPLE}|(?:복수|다수)의[ \\t]*${EXAMPLE})|` +
  `${EXAMPLE}(?:은|는|이|가|을|를|으로)?[ \\t]*(?:각각?[ \\t]*)?(?:(?:총|최소|적어도)[ \\t]*)?${AMOUNT}[ \\t]*${COUNTER}`,
  'gu',
);
const PAIR = new RegExp(
  `${EXAMPLE}(?:과|와|[ \\t]*[,·/및])[ \\t]*(?!(?:그|해당|같은|동일한|그때의|이|이전의|해당하는)[ \\t])(?:[\\p{L}\\p{N}]+[ \\t]+){1,3}${EXAMPLE}|` +
  `[가-힣]{2,}(?:과|와|[ \\t]*및|[ \\t]*[,·/])[ \\t]*(?:[가-힣]{2,}[ \\t]+){1,3}${EXAMPLE}(?:을|를|은|는|에 대해)?[ \\t]*각각|` +
  `${EXAMPLE}(?:을|를|은|는)?[ \\t]*(?:각각(?:에)?|하나씩)[ \\t]*(?:(?:한|하나|1)[ \\t]*(?:가지|개|건)씩|하나씩)`,
  'u',
);
const OPTIONAL_BEFORE = /(?:최대|최다|많아도|또는|혹은|한두|(?:하나|한|1)(?:[ \t]*(?:가지|개|건))?[ \t]*(?:[~∼～/–-]|이나|나|또는|혹은))[ \t]*$/u;
const OPTIONAL_AFTER = /^(?:의|은|는|이|가|을|를|으로)?[ \t]*(?:중(?:에서)?[ \t]*(?:한|하나|1|택일|선택|고르)|까지|이하|또는|혹은|아래로)/u;

export function asksMultiple(question: string): boolean {
  const text = sample(question).normalize('NFKC').replace(/[^\S\n]+/g, ' ');
  for (const { 0: match, index } of text.matchAll(SEVERAL)) {
    if (/^다른/.test(match) && !new RegExp(`${EXAMPLE}[^.!?\\n]{0,40}$`, 'u').test(text.slice(Math.max(0, index - 52), index))) continue;
    if (!OPTIONAL_BEFORE.test(text.slice(Math.max(0, index - 30), index))
      && !OPTIONAL_AFTER.test(text.slice(index + match.length, index + match.length + 32))) return true;
  }
  const pair = PAIR.exec(text);
  return !!pair && !OPTIONAL_AFTER.test(text.slice(pair.index + pair[0].length, pair.index + pair[0].length + 32));
}
