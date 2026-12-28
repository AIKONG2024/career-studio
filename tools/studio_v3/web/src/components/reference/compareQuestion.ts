/**
 * 지금 쓰는 문항과 참고 글의 문항이 같은 물음인지 보는 화면 쪽 기준.
 * 서버의 reference_catalog.same_question(분량 표기는 questions._AMOUNT · _is_limit_only)과 같은 규칙이다.
 * 걷어 내는 것은 앞의 문항 번호와 끝의 분량 안내뿐이고, 의미 있는 숫자 · 대소문자 · 띄어쓰기 유무는 그대로 견준다.
 * 서버 규칙을 고치면 이 파일과 tests/referencePickerQuestion.test.ts 의 같은 사례를 함께 고친다.
 */

const NUM = String.raw`[+\-]?[0-9]+(?:[,.][0-9]+|[ \t]+[0-9]+)*`;
const UNIT = String.raw`(?:bytes?(?![A-Za-z0-9_])|(?:바이트|글?자)(?:(?![가-힣])|(?=이내|이하|이상|초과|내외|내로|안팎|까지|제한|미만|정도|가량|전후|쯤|로|씩|내(?![가-힣]))))`;
const AMOUNT = new RegExp(
  String.raw`(?<![A-Za-z0-9.,+\-])(?:(?:${NUM})[ \t]*(?:${UNIT})?[ \t]*[~〜∼–—-][ \t]*)?(?:${NUM})[ \t]*(?:${UNIT})`, 'i');
const SPACE_NAME = String.raw`(?:공백|띄어\s*쓰기)\s*(?:은|을|는)?\s*`;
const SPACE_RULE = new RegExp(String.raw`${SPACE_NAME}(미포함|제외(?:하고)?|빼고|없이|포함(?:하여|해서)?)(?![가-힣])`, 'g');
const LIMIT_WORDS = /글자\s*수|자수|분량|기준(?:으로)?|최대|최소|이내로?|이하|이상|초과|미만|내외|내로|안팎|정도|까지|제한|권장|추천|적정/g;
const LIMIT_PUNCTUATION = /^[\s()[\],.:;=※*→▶└·•]*$/;

const QUESTION_NUMBER = new RegExp(
  String.raw`^(?:[①-⑳]|\[\s*(?:(?:[Qq]|문항|질문)\s*)?[0-9]{1,2}\s*\]|\(\s*[0-9]{1,2}\s*\)`
  + String.raw`|[0-9]{1,2}\s*(?:\.(?![0-9])|\))`
  + String.raw`|(?:[Qq]|문항|질문)\s*[0-9]{1,2}(?:\s*(?:\.(?![0-9])|[:：)])|(?=[ \t]*\r?\n)))\s*`);
const WRAPPED_LENGTH = /(?:\([^()]+\)|\[[^[\]]+\]|（[^（）]+）|【[^【】]+】)$/;
const LENGTH_SEPARATOR = /\n\s*|(?<=[.!?。！？])\s+|(?<=주세요)\s+|(?<=주십시오)\s+|(?<=하세요)\s+|(?<=하시오)\s+/g;
/** 번호와 기호뿐인 문항(서버의 _EMPTY_QUESTION). */
const EMPTY_QUESTION = /^(?:q|문항|질문)?\s*[\d.():：\-\s]*$/i;

const FAKE_QUESTION = /^(?:(?:제목|문항|질문)\s*(?:없음|미상|미제공|정보\s*없음|모름)|없음|미상|미제공|모름|제공\s*(?:안\s*됨|되지\s*않음)|해당\s*없음|이\s*글의\s*문항|n\/?a|none|null|undefined|untitled|-+|\.+)$/i;

const words = (text: string) => text.split(/\s+/).filter(Boolean).join(' ');

/** 분량만 적힌 안내인지(questions._is_limit_only). */
function isLimitOnly(line: string): boolean {
  const n = line.normalize('NFKC');
  const rest = n.replace(new RegExp(AMOUNT.source, 'gi'), '').replace(SPACE_RULE, '').replace(LIMIT_WORDS, '');
  return rest !== n && LIMIT_PUNCTUATION.test(rest);
}

const lengthGuide = (text: string) => AMOUNT.test(text) && isLimitOnly(text);

/** 같은 물음인지 견줄 열쇠(reference_catalog._same_question_key). 문항이 아니면 빈 글자. */
export function sameQuestionKey(value: unknown): string {
  if (typeof value !== 'string') return '';
  let text = value.normalize('NFC').trim().replace(QUESTION_NUMBER, '');
  const wrapped = WRAPPED_LENGTH.exec(text);
  if (wrapped && lengthGuide(wrapped[0].slice(1, -1))) return words(text.slice(0, wrapped.index));
  // 괄호 없는 안내는 별도 줄이나 질문이 끝난 뒤의 덧붙임만 읽는다.
  if (/[0-9]/.test(text)) {
    const seps = [...text.matchAll(LENGTH_SEPARATOR)].reverse();
    for (const sep of seps) {
      if (!lengthGuide(text.slice(sep.index! + sep[0].length))) break;
      text = text.slice(0, sep.index);
    }
  }
  return words(text);
}

/** reference_catalog.same_question 과 같은 판정. */
export function sameQuestion(left: unknown, right: unknown): boolean {
  const key = sameQuestionKey(left);
  return Boolean(key) && key === sameQuestionKey(right);
}

/** 서버가 준 문항 가운데 실제 물음만 남긴다. 빈 값 · '제목 없음' · 번호나 분량뿐인 자리 표시는 문항으로 보지 않는다. */
export function realQuestion(value: unknown): string {
  if (typeof value !== 'string') return '';
  const text = value.replace(/\s+/g, ' ').trim();
  const bare = text.replace(/^[\s([{<【〈'"“‘]+|[\s)\]}>】〉'"”’]+$/g, '').trim();
  if (!bare || FAKE_QUESTION.test(bare) || EMPTY_QUESTION.test(value.trim())) return '';
  return sameQuestionKey(value) ? text : '';
}

/** 지금 쓰는 문항과 참고 글의 문항이 같은 물음인지. 어느 한쪽이 실제 문항이 아니면 견주지 않는다. */
export function compareQuestions(current: unknown, reference: unknown): 'same' | 'different' | null {
  if (!realQuestion(current) || !realQuestion(reference)) return null;
  return sameQuestion(current, reference) ? 'same' : 'different';
}
