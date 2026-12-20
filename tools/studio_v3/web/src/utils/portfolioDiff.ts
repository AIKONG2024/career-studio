export interface PortfolioSlideLike {
  id?: string;
  kind?: string;
  source_id?: string;
  title?: string;
  subtitle?: string;
  tags?: string[];
  bullets?: string[];
  metric?: string;
  decision?: string;
  image_url?: string;
  image_caption?: string;
}

export interface SlideFieldDiff {
  key: 'title' | 'subtitle' | 'metric' | 'decision' | 'bullets' | 'image' | 'image_caption' | 'tags';
  label: string;
  before: string;
  after: string;
  beforeImageUrl?: string;
  afterImageUrl?: string;
}

export type SlideDiffStatus = 'removed' | 'added' | 'moved' | 'changed' | 'moved_and_changed';

export interface PortfolioSlideDiffItem {
  key: string;
  status: SlideDiffStatus;
  slideName: string;
  headline: string;
  orderNote: string;
  beforeIndex: number | null; // 1-based
  afterIndex: number | null; // 1-based
  moved: boolean;
  changedFields: SlideFieldDiff[];
  removedPreview?: SlideFieldDiff[];
  addedPreview?: SlideFieldDiff[];
}

export interface PortfolioDiffResult {
  counts: {
    removed: number;
    added: number;
    moved: number;
    changed: number;
  };
  items: PortfolioSlideDiffItem[];
}

function normStr(val: unknown): string {
  return String(val ?? '').trim();
}

function normList(arr: unknown): string[] {
  if (!Array.isArray(arr)) return [];
  return arr.map((x) => normStr(x)).filter(Boolean);
}

function kindFallbackName(kind?: string): string {
  if (kind === 'cover') return '표지';
  if (kind === 'closing') return '마무리';
  return '제목 없는 슬라이드';
}

export function getSlideDisplayName(
  sl: PortfolioSlideLike | null | undefined,
  sourceTitleMap: Record<string, string> = {}
): string {
  if (!sl) return '제목 없는 슬라이드';
  const t = normStr(sl.title);
  if (t) return t;
  const sid = normStr(sl.source_id);
  if (sid && sourceTitleMap[sid]) return sourceTitleMap[sid];
  return kindFallbackName(sl.kind);
}

export function resolveImageDisplayName(
  url: unknown,
  attachmentNameMap: Record<string, string> = {}
): string {
  const u = normStr(url);
  if (!u) return '';
  if (attachmentNameMap[u]) return attachmentNameMap[u];
  // 내부 API 경로(/api/v3/files/src_.../file_...)는 그대로 노출하지 않고 읽기 쉬운 표시로 정리
  if (u.startsWith('/api/v3/files/')) {
    return '첨부 그림';
  }
  const parts = u.split('/');
  return parts[parts.length - 1] || '첨부 그림';
}

function kindsCompatible(a: PortfolioSlideLike, b: PortfolioSlideLike): boolean {
  const ka = normStr(a.kind) || 'project';
  const kb = normStr(b.kind) || 'project';
  if (ka === 'cover' || kb === 'cover') return ka === kb;
  if (ka === 'closing' || kb === 'closing') return ka === kb;
  return true;
}

function buildSingleSlidePreview(
  sl: PortfolioSlideLike,
  attachmentNameMap: Record<string, string>,
  side: 'before' | 'after'
): SlideFieldDiff[] {
  const fields: SlideFieldDiff[] = [];
  const push = (
    key: SlideFieldDiff['key'],
    label: string,
    val: string,
    imgUrl?: string
  ) => {
    if (!val) return;
    fields.push({
      key,
      label,
      before: side === 'before' ? val : '',
      after: side === 'after' ? val : '',
      beforeImageUrl: side === 'before' ? imgUrl : undefined,
      afterImageUrl: side === 'after' ? imgUrl : undefined,
    });
  };
  push('title', '제목', normStr(sl.title));
  push('subtitle', '부제', normStr(sl.subtitle));
  push('metric', '대표 성과(숫자)', normStr(sl.metric));
  push('decision', '핵심 선택과 이유', normStr(sl.decision));
  const bullets = normList(sl.bullets);
  if (bullets.length > 0) {
    push('bullets', '핵심 줄', bullets.map((b) => `· ${b}`).join('\n'));
  }
  const imgUrl = normStr(sl.image_url);
  if (imgUrl) {
    push('image', '그림', resolveImageDisplayName(imgUrl, attachmentNameMap), imgUrl);
  }
  push('image_caption', '그림 설명', normStr(sl.image_caption));
  const tags = normList(sl.tags);
  if (tags.length > 0) {
    push('tags', '꼬리표', tags.map((t) => `#${t}`).join(' '));
  }
  return fields;
}

function diffMatchedSlideFields(
  cur: PortfolioSlideLike,
  next: PortfolioSlideLike,
  attachmentNameMap: Record<string, string>
): SlideFieldDiff[] {
  const out: SlideFieldDiff[] = [];

  const cmpText = (key: SlideFieldDiff['key'], label: string, a: string, b: string) => {
    if (a !== b) {
      out.push({ key, label, before: a, after: b });
    }
  };

  cmpText('title', '제목', normStr(cur.title), normStr(next.title));
  cmpText('subtitle', '부제', normStr(cur.subtitle), normStr(next.subtitle));
  cmpText('metric', '대표 성과(숫자)', normStr(cur.metric), normStr(next.metric));
  cmpText('decision', '핵심 선택과 이유', normStr(cur.decision), normStr(next.decision));

  const curBullets = normList(cur.bullets).map((b) => `· ${b}`).join('\n');
  const nextBullets = normList(next.bullets).map((b) => `· ${b}`).join('\n');
  cmpText('bullets', '핵심 줄', curBullets, nextBullets);

  const curImgUrl = normStr(cur.image_url);
  const nextImgUrl = normStr(next.image_url);
  if (curImgUrl !== nextImgUrl) {
    out.push({
      key: 'image',
      label: '그림',
      before: resolveImageDisplayName(curImgUrl, attachmentNameMap),
      after: resolveImageDisplayName(nextImgUrl, attachmentNameMap),
      beforeImageUrl: curImgUrl || undefined,
      afterImageUrl: nextImgUrl || undefined,
    });
  }

  cmpText('image_caption', '그림 설명', normStr(cur.image_caption), normStr(next.image_caption));

  const curTags = normList(cur.tags).map((t) => `#${t}`).join(' ');
  const nextTags = normList(next.tags).map((t) => `#${t}`).join(' ');
  cmpText('tags', '꼬리표', curTags, nextTags);

  return out;
}

export function buildPortfolioSlideDiff(
  curSlides: PortfolioSlideLike[],
  nextSlides: PortfolioSlideLike[],
  sourceTitleMap: Record<string, string> = {},
  attachmentNameMap: Record<string, string> = {}
): PortfolioDiffResult {
  const curList = Array.isArray(curSlides) ? curSlides : [];
  const nextList = Array.isArray(nextSlides) ? nextSlides : [];

  const matchedCurToNext = new Map<number, number>();
  const matchedNextToCur = new Map<number, number>();

  const tryPair = (ci: number, ni: number) => {
    if (matchedCurToNext.has(ci) || matchedNextToCur.has(ni)) return false;
    if (!kindsCompatible(curList[ci], nextList[ni])) return false;
    matchedCurToNext.set(ci, ni);
    matchedNextToCur.set(ni, ci);
    return true;
  };

  // 1단계: id 일치
  for (let ci = 0; ci < curList.length; ci += 1) {
    const cid = normStr(curList[ci]?.id);
    if (!cid) continue;
    for (let ni = 0; ni < nextList.length; ni += 1) {
      if (normStr(nextList[ni]?.id) === cid && tryPair(ci, ni)) break;
    }
  }

  // 2단계: source_id 일치
  for (let ci = 0; ci < curList.length; ci += 1) {
    if (matchedCurToNext.has(ci)) continue;
    const csid = normStr(curList[ci]?.source_id);
    if (!csid) continue;
    for (let ni = 0; ni < nextList.length; ni += 1) {
      if (normStr(nextList[ni]?.source_id) === csid && tryPair(ci, ni)) break;
    }
  }

  // 3단계: 표지(cover)·마무리(closing) 종류 일치
  for (const specialKind of ['cover', 'closing']) {
    for (let ci = 0; ci < curList.length; ci += 1) {
      if (matchedCurToNext.has(ci)) continue;
      if (normStr(curList[ci]?.kind) !== specialKind) continue;
      for (let ni = 0; ni < nextList.length; ni += 1) {
        if (normStr(nextList[ni]?.kind) === specialKind && tryPair(ci, ni)) break;
      }
    }
  }

  // 4단계: 제목 일치 (대소문자/양끝 공백 무시)
  for (let ci = 0; ci < curList.length; ci += 1) {
    if (matchedCurToNext.has(ci)) continue;
    const ct = normStr(curList[ci]?.title).toLowerCase();
    if (!ct) continue;
    for (let ni = 0; ni < nextList.length; ni += 1) {
      if (normStr(nextList[ni]?.title).toLowerCase() === ct && tryPair(ci, ni)) break;
    }
  }

  const items: PortfolioSlideDiffItem[] = [];
  const counts = { removed: 0, added: 0, moved: 0, changed: 0 };

  // 빠지는 슬라이드를 먼저 분명히 알린다
  for (let ci = 0; ci < curList.length; ci += 1) {
    if (matchedCurToNext.has(ci)) continue;
    const sl = curList[ci];
    const name = getSlideDisplayName(sl, sourceTitleMap);
    counts.removed += 1;
    items.push({
      key: `removed:${ci}:${normStr(sl?.id) || name}`,
      status: 'removed',
      slideName: name,
      headline: `'${name}' 슬라이드가 빠져요`,
      orderNote: `지금 ${ci + 1}번째 슬라이드`,
      beforeIndex: ci + 1,
      afterIndex: null,
      moved: false,
      changedFields: [],
      removedPreview: buildSingleSlidePreview(sl, attachmentNameMap, 'before'),
    });
  }

  // 제안된 차례대로 추가 · 이동 · 내용 변경 슬라이드를 쌓는다
  for (let ni = 0; ni < nextList.length; ni += 1) {
    const sl = nextList[ni];
    const matchedCi = matchedNextToCur.get(ni);
    if (matchedCi === undefined) {
      const name = getSlideDisplayName(sl, sourceTitleMap);
      counts.added += 1;
      items.push({
        key: `added:${ni}:${normStr(sl?.id) || name}`,
        status: 'added',
        slideName: name,
        headline: `'${name}' 슬라이드가 새로 들어가요`,
        orderNote: `${ni + 1}번째 자리에 추가`,
        beforeIndex: null,
        afterIndex: ni + 1,
        moved: false,
        changedFields: [],
        addedPreview: buildSingleSlidePreview(sl, attachmentNameMap, 'after'),
      });
      continue;
    }

    const curSl = curList[matchedCi];
    const moved = matchedCi !== ni;
    const changedFields = diffMatchedSlideFields(curSl, sl, attachmentNameMap);
    if (!moved && changedFields.length === 0) continue;

    const curName = getSlideDisplayName(curSl, sourceTitleMap);
    const nextName = getSlideDisplayName(sl, sourceTitleMap);
    const displayName = curName === nextName ? nextName : `${curName} → ${nextName}`;

    if (moved) counts.moved += 1;
    if (changedFields.length > 0) counts.changed += 1;

    const status: SlideDiffStatus =
      moved && changedFields.length > 0
        ? 'moved_and_changed'
        : moved
        ? 'moved'
        : 'changed';

    const orderNote = moved
      ? `${matchedCi + 1}번째에서 ${ni + 1}번째로 옮겨져요`
      : `${ni + 1}번째 자리 유지`;

    items.push({
      key: `matched:${matchedCi}:${ni}:${normStr(sl?.id) || nextName}`,
      status,
      slideName: displayName,
      headline: `'${curName}' 슬라이드`,
      orderNote,
      beforeIndex: matchedCi + 1,
      afterIndex: ni + 1,
      moved,
      changedFields,
    });
  }

  return { counts, items };
}
