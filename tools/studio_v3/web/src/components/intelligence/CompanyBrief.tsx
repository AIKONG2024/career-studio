import { useId } from 'react';
import { ExternalLink, FileText, Link2, Sparkles } from 'lucide-react';
import './CompanyBrief.css';

/** 기업 조사의 첫 화면에 보일 요약. 값은 서버가 주는 그대로이고 모르는 값도 받아 둔다 */
export type ResearchBrief = {
  company: string;
  role: string;
  site_url: string;
  /** verified · ambiguous · missing */
  site_state: string;
  coverage: Array<{ label: string; state: string; title?: string; url?: string; fetched_at?: string; date?: string }>;
  items: Array<{
    kind: string;
    text: string;
    /** company · posting · interpretation · question */
    basis: string;
    citations: Array<{ title: string; url?: string; publisher?: string; published?: string; checked?: string; quote: string }>;
  }>;
};

export type CompanyBriefProps = {
  brief: ResearchBrief;
  onSources?: () => void;
  onAdd?: () => void;
  onMatch?: () => void;
  disabled?: boolean;
};

type Item = ResearchBrief['items'][number];
type Citation = Item['citations'][number];

/** 한 갈래에서 바로 보이는 항목 수. 나머지는 접어 둔다 */
export const SHOWN = 2;

const STATE_WORD: Record<string, string> = {
  body: '본문 확인',
  summary: '요약만 확인',
  previous: '지난 자료',
  missing: '미확인',
};
/** 출처마다의 상태를 한 낱말로. 모르는 값은 확인했다고 넘겨짚지 않는다 */
export const stateWord = (state: string) => STATE_WORD[state] ?? '확인 전';

export const BASIS_WORD: Record<string, string> = {
  posting: '공고에 적힘',
  company: '회사 발표',
  interpretation: '해석',
  question: '내가 확인할 것',
};
const BASIS_RANK: Record<string, number> = { posting: 0, company: 1, interpretation: 2, question: 3 };

type Group = { kind: string; title: string; hint: string };
type Part = { key: string; title: string; groups: Group[] };

/** 세 물음과 그 아래 갈래. 차례가 곧 보이는 차례다 */
export const PARTS: Part[] = [
  {
    key: 'work',
    title: '여기서 무슨 일을 하는가',
    groups: [
      { kind: 'customer', title: '고객이 겪는 문제', hint: '고객이 겪는 문제는 확인한 자료에 없어요' },
      { kind: 'solution', title: '회사가 내놓은 답', hint: '회사의 제품이나 대응은 확인한 자료에 없어요' },
      { kind: 'duty', title: '공고가 말한 업무', hint: '공고에서 업무를 읽지 못했어요' },
    ],
  },
  {
    key: 'why',
    title: '왜 이 회사인가',
    groups: [
      { kind: 'change', title: '최근 변화', hint: '최근 변화는 확인한 자료에 없어요' },
      { kind: 'comparison', title: '다른 곳과 다른 점', hint: '비교할 근거가 아직 없어요' },
      { kind: 'culture', title: '일하는 방식과 문화', hint: '문화는 확인한 자료에 없어요' },
      { kind: 'reason', title: '내가 고를 까닭', hint: '고를 까닭은 아직 정리하지 않았어요' },
    ],
  },
  {
    key: 'prepare',
    title: '무엇을 준비할까',
    groups: [
      { kind: 'experience', title: '내 경험에서 찾아볼 것', hint: '찾아볼 물음이 아직 없어요' },
      { kind: 'document', title: '공고가 정한 서류', hint: '공고에 정한 서류가 적혀 있지 않아요' },
      { kind: 'interview', title: '면접에서 되물을 것', hint: '되물을 것이 아직 없어요' },
    ],
  },
];
const KNOWN = new Set(PARTS.flatMap((part) => part.groups.map((group) => group.kind)));

const clean = (value: string | undefined) => (value ?? '').replace(/\s+/g, ' ').trim();

/** http(s) 주소만 연다. 그 밖의 것은 링크로 만들지 않는다 */
export function safeUrl(value: string | undefined): string {
  const raw = clean(value);
  if (!raw) return '';
  try {
    const url = new URL(raw);
    return url.protocol === 'https:' || url.protocol === 'http:' ? url.href : '';
  } catch {
    return '';
  }
}

/** 화면에 보일 짧은 주소: 앞의 www 와 끝의 / 를 걷는다 */
export function shortUrl(value: string): string {
  try {
    const url = new URL(value);
    const path = url.pathname === '/' ? '' : url.pathname.replace(/\/$/, '');
    return decodeURIComponent(url.host.replace(/^www\./, '') + path + url.search);
  } catch {
    return value;
  }
}

/** '제품 본문 확인 · 고객 사례 미확인 · 공고 본문 확인' 한 줄 */
export function coverageLine(coverage: ResearchBrief['coverage']): string {
  if (coverage.length > 4) {
    return ['body', 'summary', 'previous', 'missing'].flatMap(state => {
      const n = coverage.filter(e => e.state === state && clean(e.label)).length;
      return n ? [`${stateWord(state)} ${n}곳`] : [];
    }).join(' · ');
  }
  return coverage
    .filter((entry) => clean(entry.label))
    .map((entry) => `${clean(entry.label)} ${stateWord(entry.state)}`)
    .join(' · ');
}

/** 빈 글은 빼고, 같은 글은 한 번만, 공고 · 회사 발표를 해석 · 물음보다 앞에 둔다(같은 근거끼리는 받은 차례) */
export function tidyItems(items: Item[]): Item[] {
  const seen = new Set<string>();
  return items
    .map((item, at) => ({ item, at }))
    .filter(({ item }) => {
      const key = `${item.kind}\n${clean(item.text)}`;
      if (!clean(item.text) || seen.has(key)) return false;
      seen.add(key);
      return true;
    })
    .sort((a, b) => (BASIS_RANK[a.item.basis] ?? 4) - (BASIS_RANK[b.item.basis] ?? 4) || a.at - b.at)
    .map(({ item }) => item);
}

/** 갈래에 들지 않는 항목. 버리지 않고 따로 보인다 */
export const otherItems = (items: Item[]) => tidyItems(items).filter((item) => !KNOWN.has(item.kind));

const SITE: Record<string, { word: string; tone: string }> = {
  verified: { word: '공식 사이트 확인', tone: 'ok' },
  ambiguous: { word: '이름이 같은 다른 회사일 수 있어요', tone: 'watch' },
  missing: { word: '공식 사이트를 찾지 못했어요', tone: 'watch' },
};
export const siteStatus = (state: string) => SITE[state] ?? SITE.missing;

function Basis({ basis }: { basis: string }) {
  const word = BASIS_WORD[basis];
  if (!word) return null;
  return <span className="cb-basis" data-basis={basis}>{word}</span>;
}

function CitationView({ cite }: { cite: Citation }) {
  const url = safeUrl(cite.url);
  const who = [clean(cite.publisher), clean(cite.title)].filter(Boolean).join(' · ');
  const quote = clean(cite.quote);
  return (
    <li className="cb-cite">
      {quote && <blockquote>{quote}</blockquote>}
      <p className="cb-cite-meta">
        <span>{who || '제목 없는 자료'}</span>
        {clean(cite.published) && <span>{clean(cite.published)} 발표</span>}
        {clean(cite.checked) && <span>{clean(cite.checked)}에 확인</span>}
      </p>
      {url && (
        <a className="cb-link" href={url} target="_blank" rel="noopener noreferrer">
          <span>{shortUrl(url)}</span>
          <ExternalLink size={13} aria-hidden="true" />
          <span className="cb-sr">새 창에서 열기</span>
        </a>
      )}
    </li>
  );
}

function ItemView({ item }: { item: Item }) {
  const cites = item.citations.filter((cite) => clean(cite.quote) || clean(cite.title) || safeUrl(cite.url));
  const first = cites[0];
  const needsProof = (item.basis === 'company' || item.basis === 'posting') && !cites.length;
  return (
    <li className="cb-item" data-basis={item.basis}>
      <p className="cb-text">{clean(item.text)}</p>
      <div className="cb-item-foot">
        <Basis basis={item.basis} />
        {needsProof && <span className="cb-noproof">붙은 근거가 없어요</span>}
      </div>
      {first && (
        <details className="cb-proof">
          <summary>
            근거 보기
            <span className="cb-proof-from">
              {clean(first.publisher) || clean(first.title) || shortUrl(safeUrl(first.url))}
              {clean(first.published) && ` · ${clean(first.published)}`}
              {cites.length > 1 && ` 외 ${cites.length - 1}곳`}
            </span>
          </summary>
          <ul>{cites.map((cite, at) => <CitationView key={at} cite={cite} />)}</ul>
        </details>
      )}
    </li>
  );
}

function ItemList({ items }: { items: Item[] }) {
  const rest = items.slice(SHOWN);
  return (
    <>
      <ul className="cb-items">{items.slice(0, SHOWN).map((item, at) => <ItemView key={at} item={item} />)}</ul>
      {rest.length > 0 && (
        <details className="cb-more">
          <summary>{rest.length}개 더 보기</summary>
          <ul className="cb-items">{rest.map((item, at) => <ItemView key={at} item={item} />)}</ul>
        </details>
      )}
    </>
  );
}

function PartView({ part, items, id, role }: { part: Part; items: Item[]; id: string; role: string }) {
  const filled = part.groups.filter((group) => items.some((item) => item.kind === group.kind));
  const empty = part.groups.filter((group) => !items.some((item) => item.kind === group.kind));
  return (
    <section className="cb-part" aria-labelledby={id}>
      <h3 id={id}>{part.title}</h3>
      {filled.length === 0 ? (
        <p className="cb-empty">확인한 자료에서 찾지 못해 비워 두었어요.</p>
      ) : (
        <div className="cb-groups">
          {filled.map((group) => (
            <div className="cb-group" key={group.kind}>
              <h4>{group.kind === 'duty' && clean(role) ? `공고가 말한 ${clean(role)} 업무` : group.title}</h4>
              <ItemList items={items.filter((item) => item.kind === group.kind)} />
            </div>
          ))}
        </div>
      )}
      {filled.length > 0 && empty.length > 0 && (
        <p className="cb-gaps">
          <span className="cb-sr">비어 있는 갈래: </span>
          {empty.map((group) => group.hint).join(' · ')}
        </p>
      )}
    </section>
  );
}

/** 지원할 곳의 기업 조사 첫 화면. 자료를 고치거나 저장하지 않고, 누르는 일은 부모가 맡는다 */
export function CompanyBrief({ brief, onSources, onAdd, onMatch, disabled = false }: CompanyBriefProps) {
  const uid = useId();
  const items = tidyItems(brief.items ?? []);
  const others = items.filter((item) => !KNOWN.has(item.kind));
  const coverage = (brief.coverage ?? []).filter((entry) => clean(entry.label));
  const site = siteStatus(brief.site_state);
  const siteUrl = brief.site_state === 'missing' ? '' : safeUrl(brief.site_url);
  const gaps = coverage.filter((entry) => !(entry.state in STATE_WORD) || entry.state === 'missing').length;
  const askAdd = brief.site_state !== 'verified' || gaps > 0;
  const company = clean(brief.company);
  const used = Object.keys(BASIS_WORD).filter((basis) => items.some((item) => item.basis === basis));

  return (
    <article className="company-brief" aria-label={company ? `${company} 기업 조사 요약` : '기업 조사 요약'}>
      <div className="cb-check" data-tone={site.tone}>
        <div className="cb-site">
          <span className="cb-dot" aria-hidden="true" />
          <strong>{site.word}</strong>
          {siteUrl && (
            <a className="cb-link" href={siteUrl} target="_blank" rel="noopener noreferrer">
              <span>{shortUrl(siteUrl)}</span>
              <ExternalLink size={13} aria-hidden="true" />
              <span className="cb-sr">새 창에서 열기</span>
            </a>
          )}
        </div>
        {coverage.length > 0 ? (
          <details className="cb-coverage">
            <summary>
              <span className="cb-sr">읽은 자료: </span>
              {coverageLine(coverage)}
            </summary>
            <ul>
              {coverage.map((entry, at) => {
                const url = safeUrl(entry.url);
                return (
                  <li key={at} data-state={entry.state in STATE_WORD ? entry.state : 'missing'}>
                    <span className="cb-cov-label">{clean(entry.label)}</span>
                    <span className="cb-cov-state">{stateWord(entry.state)}</span>
                    <span className="cb-cov-src">
                      {clean(entry.title) && <span>{clean(entry.title)}</span>}
                      {clean(entry.fetched_at ?? entry.date) && <span>{clean(entry.fetched_at ?? entry.date)}</span>}
                      {url && (
                        <a className="cb-link" href={url} target="_blank" rel="noopener noreferrer">
                          <span>{shortUrl(url)}</span>
                          <ExternalLink size={13} aria-hidden="true" />
                          <span className="cb-sr">새 창에서 열기</span>
                        </a>
                      )}
                      {!clean(entry.title) && !clean(entry.fetched_at ?? entry.date) && !url && <span>읽은 자료가 없어요</span>}
                    </span>
                  </li>
                );
              })}
            </ul>
          </details>
        ) : (
          <p className="cb-coverage-none">아직 읽은 자료가 없어요.</p>
        )}
        {askAdd && onAdd && (
          <div className="cb-add">
            <p>
              {brief.site_state === 'ambiguous'
                ? '찾은 사이트가 이 회사의 것인지 확실하지 않아요. 맞는 주소를 알려 주면 그 자료로 다시 봐요.'
                : brief.site_state !== 'verified'
                  ? '공식 사이트 주소를 알려 주면 그 자료로 다시 봐요.'
                  : '확인하지 못한 자료가 있어요. 아는 주소가 있으면 더해 주세요.'}
            </p>
            <button type="button" className="cb-btn" onClick={onAdd} disabled={disabled}>
              <Link2 size={15} aria-hidden="true" />
              주소 더하기
            </button>
          </div>
        )}
      </div>

      {used.length > 0 && (
        <p className="cb-legend">
          <span>표시의 뜻</span>
          {used.map((basis) => <Basis key={basis} basis={basis} />)}
        </p>
      )}

      <div className="cb-parts">
        {PARTS.map((part) => (
          <PartView key={part.key} part={part} id={`${uid}-${part.key}`} role={brief.role} items={items} />
        ))}
        {others.length > 0 && (
          <section className="cb-part" aria-labelledby={`${uid}-other`}>
            <h3 id={`${uid}-other`}>그 밖에 읽은 내용</h3>
            <ItemList items={others} />
          </section>
        )}
      </div>

      {(onMatch || onSources) && (
        <div className="cb-actions">
          {onMatch && (
            <button type="button" className="cb-btn cb-primary" onClick={onMatch} disabled={disabled}>
              <Sparkles size={15} aria-hidden="true" />
              나 × 회사 매칭
            </button>
          )}
          {onSources && (
            <button type="button" className="cb-btn" onClick={onSources} disabled={disabled}>
              <FileText size={15} aria-hidden="true" />
              원문 목록
            </button>
          )}
        </div>
      )}
    </article>
  );
}
