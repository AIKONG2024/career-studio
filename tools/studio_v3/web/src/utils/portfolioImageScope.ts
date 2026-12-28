// 포트폴리오에서 보여 주고 고를 수 있는 경험·그림·참고 자료의 범위.
// 서버는 이력서에서만 고른 경험을 포트폴리오에 넣지 않고, 제안의 그림은 그 장의 경험 첨부여야 받는다(document_material.check_patch).
// 화면도 같은 범위만 보여 줘서 고를 수 있는데 받을 수 없거나, 다른 서류용 그림이 새는 일이 없게 한다.
import type { AttachmentItem, SourceItem } from '../types';

export interface ScopeTarget {
  linked_source_ids?: string[] | null;
  resume_only_source_ids?: string[] | null;
  excluded_source_ids?: string[] | null;
}

export interface ImageChoice {
  id: string;
  url: string;
  /** 고르는 칸에 보일 이름. 경로를 떼고, 없으면 순번으로 */
  label: string;
}

function ids(list: unknown): string[] {
  return Array.isArray(list) ? list.filter((v): v is string => typeof v === 'string' && v !== '') : [];
}

/** 이 지원서의 포트폴리오에 쓸 수 있는 경험 ID. 연결한 경험에서 이력서 전용만 뺀다. 없으면 빈 목록으로 본다. */
export function portfolioSourceIds(target: ScopeTarget | null | undefined): string[] {
  const omitted = new Set([...ids(target?.resume_only_source_ids), ...ids(target?.excluded_source_ids)]);
  return Array.from(new Set(ids(target?.linked_source_ids))).filter((id) => !omitted.has(id));
}

/** 포트폴리오 화면의 연결 경험. 연결 순서를 따른다. */
export function portfolioSources(sources: SourceItem[], target: ScopeTarget | null | undefined): SourceItem[] {
  const byId = new Map(sources.map((s) => [s.id, s] as const));
  return portfolioSourceIds(target).map((id) => byId.get(id)).filter((s): s is SourceItem => Boolean(s));
}

/** 파일 이름에서 경로를 떼어 보이는 이름만 남긴다. 비면 순번 이름. */
export function attachmentLabel(name: unknown, index: number): string {
  const raw = typeof name === 'string' ? name.trim() : '';
  const base = raw.split(/[\\/]/).pop()?.trim() || '';
  return base || `그림 ${index + 1}`;
}

function images(source: SourceItem | undefined): AttachmentItem[] {
  return (source?.attachments || []).filter((a) => a && a.is_image && typeof a.url === 'string' && a.url.startsWith('/api/v3/'));
}

/**
 * 한 장에서 고를 수 있는 그림.
 * - 경험이 연결된 장: 그 경험의 첨부 그림만(포트폴리오 범위 안일 때).
 * - 경험이 없는 프로젝트 장: 포트폴리오 범위 경험의 그림(직접 편집 화면만). 제안에서는 서버가 받지 않으므로 없음.
 * - basis: 제안을 만든 때 보낸 경험 ID. 주어지면 그 안에서만.
 */
export function slideImageChoices(
  sources: SourceItem[],
  target: ScopeTarget | null | undefined,
  slide: { kind?: string; source_id?: string } | null | undefined,
  opts: { basis?: string[] | null; forProposal?: boolean } = {}
): ImageChoice[] {
  if (!slide || (slide.kind || 'project') !== 'project') return [];
  const scope = portfolioSources(sources, target);
  const basis = opts.basis ? new Set(opts.basis) : null;
  const sid = slide.source_id || '';
  const pool = sid
    ? scope.filter((s) => s.id === sid && (!basis || basis.has(sid)))
    : opts.forProposal ? [] : scope.filter((s) => !basis || basis.has(s.id));
  const out: ImageChoice[] = [];
  const seen = new Set<string>();
  for (const s of pool) {
    for (const a of images(s)) {
      if (seen.has(a.url)) continue;
      seen.add(a.url);
      out.push({ id: a.id, url: a.url, label: attachmentLabel(a.name, out.length) });
    }
  }
  return out;
}

/** 포트폴리오 범위 그림의 주소 → 보이는 이름. 범위 밖 그림은 넣지 않는다(보일 때 ‘첨부 그림’). */
export function portfolioImageNames(sources: SourceItem[], target: ScopeTarget | null | undefined): Record<string, string> {
  const map: Record<string, string> = {};
  let n = 0;
  for (const s of portfolioSources(sources, target)) {
    for (const a of images(s)) {
      if (!map[a.url]) map[a.url] = attachmentLabel(a.name, n++);
    }
  }
  return map;
}

const FILE_CAPTION = /^[^/\\\n]+\.(?:png|jpe?g|webp|bmp|gif|svg|heic|tiff?|avif|pdf)$/i;

/** 서버 written_caption 과 같은 기준: 파일 이름이거나 첨부 이름과 같으면 사용자가 쓴 설명이 아니다. */
export function isFileNameCaption(caption: unknown, attachmentNames: string[] = []): boolean {
  const c = typeof caption === 'string' ? caption.trim() : '';
  if (!c) return false;
  return FILE_CAPTION.test(c) || attachmentNames.some((n) => typeof n === 'string' && n.trim() === c);
}

/** 그림을 바꿀 때의 설명. 사용자가 쓴 설명은 그대로 두고, 파일 이름을 설명으로 채우지 않는다. 그림을 빼면 비운다. */
export function captionAfterPick(nextUrl: string, prevCaption: unknown, attachmentNames: string[] = []): string {
  if (!nextUrl) return '';
  const prev = typeof prevCaption === 'string' ? prevCaption : '';
  return isFileNameCaption(prev, attachmentNames) ? '' : prev;
}

// 제출본과 미리보기에서 같은 사진만 보인다. 저장 데이터는 그대로 둔다.
export function visiblePicture<T extends {source_id?: string; image_url?: string; image_caption?: string}>(
  slide: T, names: Record<string, string>
): T {
  const url = slide.image_url || '';
  const owner = /^\/api\/v3\/files\/([\w-]+)\/([\w.-]+)$/.exec(url);
  if (!owner || !Object.prototype.hasOwnProperty.call(names, url) || (slide.source_id && slide.source_id !== owner[1])) {
    return {...slide, image_url: '', image_caption: ''};
  }
  const caption = (slide.image_caption || '').trim().normalize('NFC');
  return caption && [names[url], owner[2]].some(name => name.trim().normalize('NFC') === caption)
    ? {...slide, image_caption: ''} : slide;
}

/** 이 장의 지금 그림이 포트폴리오에서 보여 줄 수 있는 그림인지. */
export function imageInScope(url: unknown, allowed: ImageChoice[] | Set<string>): boolean {
  if (typeof url !== 'string' || !url) return false;
  const set = allowed instanceof Set ? allowed : new Set(allowed.map((c) => c.url));
  return set.has(url);
}
