import type { SourceNumber } from '../types_numbers';

/** 숫자 표를 고치는 일 하나. 목록이 아니라 '목록을 이렇게 바꾼다'로 넘겨, 그사이 바뀐 목록에도 다시 할 수 있게 한다. */
export interface NumberEdit {
  apply: (list: SourceNumber[]) => SourceNumber[];
  /** 누를 때 화면에서 보고 있던 그 숫자. 새로 더할 때는 없다 */
  row?: SourceNumber;
  /** 그사이 그 숫자가 바뀌었을 때 이어 묻는 말 */
  ask?: string;
  /** 적는 칸에서 온 것. 저장하지 못하면 글이 칸에 남는다 */
  form?: boolean;
}

/** kept: 저장된 것을 그대로 두기로 했다. */
export type NumberSaved = 'saved' | 'failed' | 'kept';

/** 저장을 기다리는 숫자 고침. failed 는 저장하지 못해 다시 보낼 것. */
export interface NumberJob {
  id: string;
  edit: NumberEdit;
  failed?: boolean;
  done?: Promise<NumberSaved>;
}

const FIELDS = ['value', 'meaning', 'basis', 'checked', 'public'] as const;

export const sameNumber = (a: SourceNumber, b: SourceNumber): boolean => FIELDS.every((k) => (a[k] || '') === (b[k] || ''));

export const describeNumber = (n: SourceNumber): string => FIELDS.map((k) => n[k]).filter(Boolean).join(' · ');

/** 목록에서 이 숫자의 자리. 번호로 찾고, 번호가 없으면(예전 자료나 방금 넣은 것) 적힌 것으로 찾는다. */
export const placeOf = (list: SourceNumber[], row: SourceNumber): number => {
  const at = row.id ? list.findIndex((n) => n.id === row.id) : -1;
  return at >= 0 ? at : list.findIndex((n) => (!n.id || !row.id) && n.value === row.value && n.meaning === row.meaning && n.basis === row.basis);
};

/** 묻고 아니라고 한 일. 답을 기다리는 사이 같은 단추를 한 번 더 눌렀을 때 또 묻지 않는다. */
const declined = new WeakMap<SourceNumber, string>();

/** 지금 저장된 목록에 이 일을 해도 되는가. 누를 때 보고 있던 숫자가 그대로면 묻지 않고, 그사이 바뀌었으면 묻는다. */
export function mayRedo(edit: NumberEdit, list: SourceNumber[]): boolean {
  const { row, apply, ask = '그래도 바꿀까요?', form } = edit;
  if (!row) return true;
  const there = list[placeOf(list, row)];
  if (!there) return Boolean(form) && window.confirm('그사이 이 숫자가 지워졌어요. 적은 것을 새 숫자로 더할까요?');
  const mine = apply([row])[0];
  if (sameNumber(there, row) || (mine && sameNumber(there, mine))) return true;
  if (!form && declined.get(row) === ask) return false;
  const yes = window.confirm(`그사이 이 숫자가 바뀌었어요(지금 저장된 것: ${describeNumber(there)}). ${ask}`);
  if (!yes) declined.set(row, ask);
  return yes;
}
