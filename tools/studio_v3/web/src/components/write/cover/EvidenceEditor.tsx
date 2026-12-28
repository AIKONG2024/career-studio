// 문단에 부족한 근거를 사용자가 직접 적는 작은 칸. AI를 부르지 않고, 저장 · 오류 · 닫는 때는 부모가 정한다.
// 처음 열 때의 물음과 경험 카드의 판을 붙들고 있다. 다른 문단을 열 때는 부모가 key 를 바꿔 새로 띄운다.
import { useEffect, useId, useRef, useState } from 'react';
import { ChevronDown } from 'lucide-react';
import type { SourceItem } from '../../../types';
import { registerSaveGuard } from '../../../utils/saveGuard';
import type { EvidenceRow } from './ReferenceEvidence';
import './EvidenceEditor.css';

export interface EvidenceInput {
  kind: EvidenceRow['kind'];
  index: number;
  /** 경험 카드의 칸. 회사 · 계획 메모에서는 비어 있다. */
  field: string;
  /** 새 경험이거나 회사 · 계획 메모이면 비어 있다. */
  source_id: string;
  /** 사용자가 보고 적기 시작한 판. 저장할 때 겹침을 가려낸다. */
  source_updated_at: string;
  title: string;
  text: string;
  question: string;
}

export interface EvidenceEditorProps {
  row: EvidenceRow;
  selected: SourceItem[];
  busy: boolean;
  error: string;
  saveWithPlan?: boolean;
  onCancel: () => void;
  onSave: (input: EvidenceInput) => void;
}

const TITLE_MAX = 120;
const TEXT_MAX = 2200;
const FIELDS = [
  ['context', '배경 · 문제'], ['decision', '핵심 선택과 이유'], ['action', '내가 직접 한 행동'],
  ['result_qual', '바뀐 모습'], ['insight', '배운 점 · 직무 연결'], ['summary', '한 줄 핵심'],
] as const;
const HEADING: Record<EvidenceRow['kind'], string> = { experience: '내 경험 적기', company: '회사 내용 적기', future: '계획 적기' };
const FALLBACK: Record<EvidenceRow['kind'], string> = {
  experience: '이 문단에 쓸 내 경험은 무엇인가요?', company: '이 회사에 관해 알고 있는 내용은 무엇인가요?', future: '입사한 뒤 무엇을 하고 싶나요?',
};
const size = (text: string) => [...text].length;

export function EvidenceEditor({ row, selected, busy, error, saveWithPlan, onCancel, onSave }: EvidenceEditorProps) {
  const id = useId();
  const [opened] = useState(row);
  const own = opened.kind === 'experience';
  const experiences = own ? selected.filter(source => source.kind === 'experience') : [];
  const [sourceId, setSourceId] = useState(() => (experiences.some(source => source.id === opened.source_id) ? opened.source_id : ''));
  const [field, setField] = useState<string>(() => (FIELDS.some(([key]) => key === opened.field) ? opened.field! : 'action'));
  const [title, setTitle] = useState('');
  const [text, setText] = useState('');
  // 카드마다 처음 본 판. 카드가 바뀌어도 사용자가 확인하기 전에는 새 판으로 바꾸지 않는다.
  const [seen, setSeen] = useState<Record<string, { version: string; title: string }>>({});
  const first = (source: SourceItem) => ({ version: source.updated_at, title: source.title.trim() || '제목 없는 경험' });
  const unseen = experiences.filter(source => !seen[source.id]);
  if (unseen.length) setSeen({ ...seen, ...Object.fromEntries(unseen.map(source => [source.id, first(source)])) });

  const target = experiences.find(source => source.id === sourceId);
  const gone = !!sourceId && !target;
  const changed = !!target && !!seen[sourceId] && seen[sourceId].version !== target.updated_at;
  const making = own && !sourceId;
  const cleanText = text.trim();
  const cleanTitle = title.trim();
  const textOver = size(cleanText) - TEXT_MAX;
  const titleOver = size(cleanTitle) - TITLE_MAX;
  const ready = !busy && !!cleanText && textOver <= 0 && !gone && !changed && (!making || (!!cleanTitle && titleOver <= 0));
  const existing = target?.blocks?.[field]?.trim() || '';
  const question = opened.ask.trim() || opened.question.trim() || FALLBACK[opened.kind];

  const dirty = useRef(false);
  dirty.current = !!(cleanText || cleanTitle);
  useEffect(() => registerSaveGuard(`evidence-editor:${id}`, { isDirty: () => dirty.current, place: '문단별 근거' }), [id]);

  // 누른 단추가 이 칸으로 바뀌었으니 바로 적을 수 있게 하되 화면은 움직이지 않는다.
  const box = useRef<HTMLTextAreaElement>(null);
  useEffect(() => { box.current?.focus({ preventScroll: true }); }, []);

  const cancel = () => {
    if (!dirty.current || window.confirm('적던 글이 있어요. 저장하지 않고 닫을까요?')) onCancel();
  };
  const save = () => {
    if (!ready) return;
    onSave({
      kind: opened.kind, index: opened.index, field: own ? field : '', source_id: sourceId, source_updated_at: sourceId ? seen[sourceId].version : '',
      title: making ? cleanTitle : '', text: cleanText, question,
    });
  };

  return (
    <section className="ee" aria-labelledby={`${id}-title`} aria-busy={busy}>
      <h5 id={`${id}-title`}>{HEADING[opened.kind]} <small>{opened.index}번째 문단</small></h5>
      <label className="ci-field">
        <span className="ee-question">{question}</span>
        <textarea ref={box} className="ci-input" rows={4} value={text} readOnly={busy} aria-invalid={textOver > 0} aria-describedby={`${id}-count ${id}-note`}
          onChange={e => setText(e.target.value)} />
      </label>
      <p id={`${id}-count`} className="ee-count" data-over={textOver > 0}>
        {textOver > 0 ? `${textOver.toLocaleString()}자를 줄여 주세요 · ` : ''}{size(cleanText).toLocaleString()} / {TEXT_MAX.toLocaleString()}자
      </p>

      {own && (
        <div className="ee-where">
          {(experiences.length > 0 || gone) && (
            <label className="ci-field">
              <span>넣을 경험</span>
              <select className="ci-input" value={sourceId} disabled={busy} onChange={e => setSourceId(e.target.value)}>
                {gone && <option value={sourceId} disabled>{seen[sourceId]?.title} (목록에서 빠짐)</option>}
                {experiences.map(source => <option key={source.id} value={source.id}>{source.title.trim() || '제목 없는 경험'}</option>)}
                <option value="">새 경험 만들기</option>
              </select>
            </label>
          )}
          <label className="ci-field">
            <span>적을 칸</span>
            <select className="ci-input" value={field} disabled={busy} onChange={e => setField(e.target.value)}>
              {FIELDS.map(([key, label]) => <option key={key} value={key}>{label}</option>)}
            </select>
          </label>
          {making && (
            <label className="ci-field ee-wide">
              <span>새 경험의 이름</span>
              <input className="ci-input" type="text" value={title} readOnly={busy} required aria-invalid={titleOver > 0} aria-describedby={titleOver > 0 ? `${id}-long` : undefined}
                onChange={e => setTitle(e.target.value)} />
              {titleOver > 0 && <small id={`${id}-long`} className="ee-over">이름은 {TITLE_MAX}자까지예요. {titleOver}자를 줄여 주세요.</small>}
            </label>
          )}
        </div>
      )}

      {existing && (
        <details className="ee-now">
          <summary>이 칸에 적혀 있는 글<ChevronDown size={14} aria-hidden="true" /></summary>
          <p>{existing}</p>
        </details>
      )}
      <p id={`${id}-note`} className="ee-note">
        {!own ? '적은 내용은 경험 카드가 아니라 이 문항의 구성에 남아요.'
          : making ? '새 경험으로 저장하고 이 문항에 바로 골라 둬요. 적은 숫자는 ‘확인 필요’로 들어가요.'
            : '원래 글은 그대로 두고 뒤에 이어 적어요. 새 숫자는 ‘확인 필요’로 들어가요.'}
      </p>
      <div role="status">
        {gone && <p className="ee-alert">고른 경험이 목록에서 빠졌어요. 넣을 경험을 다시 골라 주세요. 적은 글은 그대로 있어요.</p>}
        {changed && !busy && (
          <div className="ee-alert">
            <p>적는 동안 이 경험이 바뀌었어요. 바뀐 내용을 확인한 뒤 이어 적어 주세요.</p>
            <button type="button" className="ci-btn" onClick={() => { setSeen({ ...seen, [target.id]: first(target) }); box.current?.focus({ preventScroll: true }); }}>확인했어요, 이어 적기</button>
          </div>
        )}
      </div>
      {error && <p className="ci-error" role="alert">{error}</p>}
      <div className="ee-actions">
        <button type="button" className="ci-btn quiet" disabled={busy} onClick={cancel}>취소</button>
        <button type="button" className="ci-btn primary" disabled={!ready} onClick={save}>{busy ? '저장 중' : making ? '새 경험으로 저장' : own ? '이어서 저장' : saveWithPlan ? '편집한 구성과 함께 저장' : '저장'}</button>
      </div>
    </section>
  );
}
