import { useId, useState } from 'react';
import { Search } from 'lucide-react';
import './PostingReview.css';

export type PostingRole = {
  id: string;
  name: string;
  text: string;
  duties: string[];
  required: string[];
  preferred: string[];
  job_group?: string;
  deadline?: string;
  questions_raw?: string;
};

export type PostingReviewProps = {
  roles: PostingRole[];
  selectedId: string;
  onSelect: (id: string) => void;
  /** 모든 직무에 걸리는 공고의 글. 줄바꿈을 그대로 보인다 */
  common: string;
  disabled?: boolean;
  warnings?: string[];
};

/** 직무가 이보다 많으면 찾기 칸을 보인다 */
const FIND_FROM = 8;
/** 한 칸에 바로 보이는 줄 수. 나머지는 접어 둔다 */
const LINES = 6;

const tidy = (items: string[]) => [...new Set(items.map((item) => item.trim()).filter(Boolean))];
const plain = (value: string) => value.normalize('NFC').toLowerCase().replace(/\s+/g, '');
const nameOf = (role: PostingRole) => role.name.trim() || '이름을 읽지 못한 직무';

/** 찾는 말이 든 직무만 남긴다. 고른 직무는 찾는 말과 상관없이 늘 남긴다 */
export function findRoles(roles: PostingRole[], query: string, selectedId: string) {
  const needle = plain(query);
  if (!needle) return roles;
  return roles.filter(
    (role) =>
      role.id === selectedId || plain([role.name, role.job_group || '', ...role.duties].join('\n')).includes(needle),
  );
}

function Lines({ items }: { items: string[] }) {
  const lines = tidy(items);
  if (!lines.length) return <span className="pr-missing">읽은 내용에 없어요</span>;
  if (lines.length === 1) return <>{lines[0]}</>;
  const rest = lines.slice(LINES);
  return (
    <>
      <ul>{lines.slice(0, LINES).map((line) => <li key={line}>{line}</li>)}</ul>
      {rest.length > 0 && (
        <details className="pr-rest">
          <summary>{rest.length}개 더 보기</summary>
          <ul>{rest.map((line) => <li key={line}>{line}</li>)}</ul>
        </details>
      )}
    </>
  );
}

function SourceText({ label, text }: { label: string; text: string }) {
  return (
    <div className="pr-source" role="region" aria-label={label} tabIndex={0}>
      {text}
    </div>
  );
}

/** 공고에서 읽은 직무를 고르고, 고른 직무의 내용을 원문과 견줘 본다. 고치기와 저장은 부모가 맡는다 */
export function PostingReview({ roles, selectedId, onSelect, common, disabled = false, warnings = [] }: PostingReviewProps) {
  const uid = useId();
  const [query, setQuery] = useState('');
  const selected = roles.find((role) => role.id === selectedId);
  const canFind = roles.length > FIND_FROM;
  const shown = canFind ? findRoles(roles, query, selectedId) : roles;
  const matched = canFind && query.trim() ? findRoles(roles, query, '').length : roles.length;
  const shared = common.trim();
  const notes = tidy(warnings);

  const noteList = notes.length > 0 && (
    <ul className="pr-notes" aria-label="공고를 읽으며 확인할 점">
      {notes.map((note) => <li key={note}>{note}</li>)}
    </ul>
  );
  const sharedFold = shared && (
    <details className="pr-fold">
      <summary>모든 직무 공통 안내</summary>
      <SourceText label="모든 직무 공통 안내" text={shared} />
    </details>
  );

  if (!roles.length) {
    return (
      <section className="posting-review" aria-labelledby={`${uid}-title`}>
        <div className="pr-card pr-empty">
          <h3 id={`${uid}-title`}>공고에서 직무를 찾지 못했어요</h3>
          <p>지원할 직무와 상세 내용을 직접 적거나, 빠진 공고 글이나 이미지를 더해 주세요.</p>
          {noteList}
          {sharedFold}
        </div>
      </section>
    );
  }

  return (
    <section className="posting-review" aria-labelledby={`${uid}-title`}>
      <div className="pr-layout">
        <div className="pr-card pr-choose">
          <div className="pr-head">
            <h3 id={`${uid}-title`}>{roles.length === 1 ? '공고에서 읽은 직무' : '어느 직무에 지원하시나요?'}</h3>
            <span className="pr-tag">{roles.length}개 직무</span>
          </div>
          {noteList}
          {canFind && (
            <>
              <label className="pr-find">
                <Search size={16} aria-hidden="true" />
                <input
                  type="search"
                  value={query}
                  disabled={disabled}
                  placeholder="직무나 업무로 찾기"
                  aria-label="직무나 업무로 찾기"
                  onChange={(event) => setQuery(event.target.value)}
                  // 부모가 form 이어도 찾다가 제출되지 않게 한다
                  onKeyDown={(event) => { if (event.key === 'Enter') event.preventDefault(); }}
                />
              </label>
              <p className="pr-found" role="status">
                {query.trim() ? (matched ? `${matched}개 찾았어요` : '맞는 직무가 없어요. 다른 말로 찾아보세요.') : ''}
              </p>
            </>
          )}
          <div className="pr-roles" role="radiogroup" aria-labelledby={`${uid}-title`} aria-disabled={disabled || undefined}>
            {shown.map((role) => {
              const at = roles.indexOf(role);
              const duties = tidy(role.duties);
              return (
                <label key={role.id} className="pr-role">
                  <span className="pr-role-text">
                    <strong id={`${uid}-n${at}`}>{nameOf(role)}</strong>
                    <small id={`${uid}-d${at}`}>{duties.length ? duties.join(' · ') : '담당 업무를 읽지 못했어요'}</small>
                  </span>
                  <input
                    type="radio"
                    name={`${uid}-role`}
                    value={role.id}
                    checked={role.id === selectedId}
                    disabled={disabled}
                    aria-labelledby={`${uid}-n${at}`}
                    aria-describedby={`${uid}-d${at}`}
                    onChange={() => onSelect(role.id)}
                  />
                </label>
              );
            })}
          </div>
        </div>

        <div className="pr-card pr-detail">
          <p className="pr-sr" role="status">{selected ? `${nameOf(selected)} 직무의 내용을 보여 드려요` : ''}</p>
          {selected ? (
            // 직무를 바꾸면 펼쳐 둔 칸과 스크롤이 앞 직무의 자리에 남지 않게 새로 그린다
            <div key={selected.id}>
              <p className="pr-eyebrow">공고에서 읽은 내용</p>
              <div className="pr-head">
                <h3>{nameOf(selected)}</h3>
                {selected.job_group?.trim() && <span className="pr-tag pr-group">{selected.job_group.trim()}</span>}
              </div>
              <dl>
                <div><dt>담당 업무</dt><dd><Lines items={selected.duties} /></dd></div>
                <div><dt>필수 요건</dt><dd><Lines items={selected.required} /></dd></div>
                <div><dt>우대 사항</dt><dd><Lines items={selected.preferred} /></dd></div>
              </dl>
              {sharedFold}
              <details className="pr-fold">
                <summary>이 직무의 공고 원문</summary>
                {selected.text.trim()
                  ? <SourceText label={`${nameOf(selected)} 공고 원문`} text={selected.text.trim()} />
                  : <p className="pr-missing">이 직무만 따로 읽은 원문이 없어요.</p>}
              </details>
            </div>
          ) : (
            <>
              <h3>직무를 고르면 내용을 보여 드려요</h3>
              <p className="pr-lead">담당 업무, 필수 요건, 우대 사항을 공고 원문과 견줘 볼 수 있어요.</p>
              {sharedFold}
            </>
          )}
        </div>
      </div>
    </section>
  );
}
