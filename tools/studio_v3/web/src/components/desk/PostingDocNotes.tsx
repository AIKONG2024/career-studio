import { useId, useState } from 'react';
import { ClipboardList } from 'lucide-react';
import type { TargetItem } from '../../types';
import type { DeskTab } from '../../utils/locationMemory';

/**
 * 지금 직무의 공고가 서류를 어떻게 내라고 적은 문장들.
 * research_brief.items 가운데 kind 'document' · basis 'posting' 인 것만 쓰고, 문장은 자르지 않고 그대로 둔다.
 * 문장 속 낱말로 '필수'나 '충족'을 판정하지 않는다.
 */
export function postingDocumentNotes(target: Pick<TargetItem, 'id'> & { research_brief?: unknown }): string[] {
  const brief = target.research_brief as { items?: unknown } | null | undefined;
  const items = Array.isArray(brief?.items) ? brief.items : [];
  const seen = new Set<string>();
  const out: string[] = [];
  for (const raw of items) {
    const item = raw as { kind?: unknown; basis?: unknown; text?: unknown } | null;
    if (!item || item.kind !== 'document' || item.basis !== 'posting' || typeof item.text !== 'string') continue;
    const text = item.text.trim();
    if (!text || seen.has(text)) continue;
    seen.add(text);
    out.push(text);
  }
  return out;
}

/** 서류 탭마다 그 서류 이름이 나오는 문장. 어느 탭에 보일지만 정하고, 내야 하는지는 정하지 않는다 */
const MENTIONS: Partial<Record<DeskTab, RegExp>> = {
  cover: /자기\s*소개서|자소서/,
  resume: /이력서/,
  portfolio: /포트폴리오/,
  career: /경력\s*기술서/,
  project: /프로젝트\s*(?:정리|기술서|소개서)/,
};
export function notesForTab(notes: string[], tab: DeskTab): string[] {
  const mention = MENTIONS[tab];
  return mention ? notes.filter((note) => mention.test(note)) : [];
}

/** 서류 쓰는 탭 위의 접힌 안내. 해당 문장이 없으면 아무것도 그리지 않는다 */
export function PostingDocHint({ notes }: { notes: string[] }) {
  if (!notes.length) return null;
  return (
    <details className="posting-doc-hint">
      <summary>
        <ClipboardList size={14} aria-hidden="true" />
        공고의 서류 안내 {notes.length}개
      </summary>
      <ul>{notes.map((note) => <li key={note}>{note}</li>)}</ul>
      <small>공고에 적힌 문장 그대로예요. 제출 준비에서 하나씩 확인 표시를 할 수 있어요.</small>
    </details>
  );
}

/* ---------- 제출 화면의 직접 확인 ---------- */

/** 이 창에만 두는 확인 표시. 지원서 · 공고 · 문장이 다르면 다른 칸이다 */
const checked = new Set<string>();

/** 공고가 바뀌면 다른 열쇠가 되도록 직무와 공고 글로 짧은 지문을 만든다 */
export function postingKey(target: Pick<TargetItem, 'role' | 'posting_text'>): string {
  const source = `${target.role || ''}\n${target.posting_text || ''}`;
  let h = 2166136261;
  for (let i = 0; i < source.length; i++) {
    h ^= source.charCodeAt(i);
    h = Math.imul(h, 16777619);
  }
  return `${source.length}:${(h >>> 0).toString(36)}`;
}

export const checkKey = (targetId: string, posting: string, note: string) => `${targetId}\u0000${posting}\u0000${note}`;
export const isChecked = (key: string) => checked.has(key);
export function setChecked(key: string, on: boolean) {
  if (on) checked.add(key);
  else checked.delete(key);
}

/** 공고가 지정한 서류 안내를 원문 그대로 보이고, 사용자가 직접 확인했는지 표시하게 한다. 제출을 막지 않는다 */
export function PostingDocChecklist({ target, notes }: {
  target: Pick<TargetItem, 'id' | 'role' | 'posting_text'>;
  notes: string[];
}) {
  const id = useId();
  const [, redraw] = useState(0);
  if (!notes.length) return null;
  const posting = postingKey(target);
  const keys = notes.map((note) => checkKey(target.id, posting, note));
  const done = keys.filter(isChecked).length;
  return (
    <section className="dr-panel dr-posting-docs" aria-labelledby={`${id}-title`}>
      <h3 id={`${id}-title`}>공고의 서류 안내<b>{done}/{notes.length}</b></h3>
      <ul>
        {notes.map((note, i) => (
          <li key={keys[i]}>
            <label>
              <input
                type="checkbox"
                checked={isChecked(keys[i])}
                onChange={(e) => {
                  setChecked(keys[i], e.target.checked);
                  redraw((n) => n + 1);
                }}
              />
              <span>{note}</span>
            </label>
          </li>
        ))}
      </ul>
      <p>공고에 적힌 문장 그대로예요. 직접 확인했으면 표시하세요. 표시는 이 창에만 남고 내려받기를 막지 않아요.</p>
    </section>
  );
}
