type Line = { label: string; text: string; sourceId?: string };
type Data = Record<string, unknown>;

function asData(value: unknown): Data | undefined {
  if (value === null || typeof value !== 'object') return;
  const prototype = Object.getPrototypeOf(value);
  if (prototype === Object.prototype || prototype === null) return value as Data;
}

function list(value: unknown): readonly unknown[] {
  return Array.isArray(value) ? value : [];
}

function sourceId(value: unknown): string | undefined {
  return typeof value === 'string' && /^[\w-]+$/.test(value) ? value : undefined;
}

function omitted(data: Data): boolean {
  return data.hidden === true || data.deleted === true || data.excluded === true;
}

// 본문 칸에 섞여 들어온 제안 블록과 내부 참조도 그대로 표시하지 않는다.
const JSON_BLOCK = /^[ \t]*```[ \t]*(?:(?:json|v3-[a-z-]+)[ \t]*\r?\n|\r?\n(?=[ \t]*\{))[\s\S]*?(?:^[ \t]*```[ \t]*(?=\r?$)|(?![\s\S]))/gim;
const JSON_HEADER_LINE = /^\s*\{[ \t]*"[^\r\n]*\}[ \t]*(?:\r?\n|$)/;
const PLAIN_JSON = /^\s*(?:\{\s*(?:"|})|\[\s*(?:\{|"))/m;
const INTERNAL_ID = /\b(?:src|tgt|out|m|prop|att|undo)_[0-9a-f]{8,16}\b/i;
const FILE_PATH = /(?:^|[\s("'\x60])(?:file:\/\/|\/[\w.-]+\/|(?:[.]\.?|~)\/|[a-z]:\\)/i;
const FILE_NAME = /(?:^|[\s("'\x60])[^\s"'()]+\.(?:pdf|png|jpe?g|webp|docx?|pptx?|xlsx?)(?=$|[\s"'\x60),.!?])/i;

const RECORD_FIELDS = [
  ['title', '제목'],
  ['role', '내 역할'],
  ['context', '배경'],
  ['decision', '선택과 근거'],
  ['action', '한 일'],
  ['result', '결과'],
  ['tools', '사용 기술'],
] as const;

export function evidenceLines(kind: string, data: unknown): Array<{ label: string; text: string; sourceId?: string }> {
  const draft = asData(data);
  if (!draft || omitted(draft)) return [];

  const lines: Line[] = [];
  const add = (label: string, value: unknown, sid?: string, paragraphs = false) => {
    if (typeof value !== 'string') return;
    const body = value.replace(JSON_BLOCK, '\n').replace(JSON_HEADER_LINE, '').trim();
    const parts = paragraphs ? body.split(/\r?\n[ \t]*\r?\n(?:[ \t]*\r?\n)*/) : [body];
    for (const part of parts) {
      const text = part.trim();
      if (!text || PLAIN_JSON.test(text) || INTERNAL_ID.test(text) || FILE_PATH.test(text) || FILE_NAME.test(text)) continue;
      lines.push(sid ? { label, text, sourceId: sid } : { label, text });
    }
  };
  const cover = (label: string, value: unknown) => {
    const variant = asData(value);
    if (variant && !omitted(variant)) add(label, variant.text, undefined, true);
  };
  const excluded = new Set(list(draft.excluded_source_ids));

  switch (kind) {
    case 'v3-cover-draft': {
      if (draft.noPlace === true) break;
      const edits = list(draft.edits);
      if (draft.rewrite === true || edits.length) {
        const replacements = edits.flatMap(value => {
          const edit = asData(value);
          const at = edit?.at;
          return edit && !omitted(edit) && typeof at === 'number' && Number.isSafeInteger(at) && at >= 0
            ? [{ at, text: edit.new }] : [];
        });
        replacements.sort((a, b) => a.at - b.at);
        for (const replacement of replacements) add('자소서 · 새 문장', replacement.text);
      } else {
        cover('자소서 본문', draft);
      }
      break;
    }
    case 'v3-cover-ab':
      cover('A안', draft.variant_a);
      cover('B안', draft.variant_b);
      break;
    case 'v3-cover-compare': {
      const slots = asData(draft.slots);
      cover('첫 번째 글', slots?.a);
      cover('두 번째 글', slots?.b);
      break;
    }
    case 'v3-resume-patch': {
      add('이력서 · 헤드라인', draft.headline);
      add('이력서 · 핵심 요약', draft.summary);
      const groups = asData(draft.bullets_by_source) ?? {};
      const order = new Set([...list(draft.source_order), ...Object.keys(groups)]);
      for (const key of order) {
        const sid = sourceId(key);
        if (!sid || excluded.has(sid) || !Object.prototype.hasOwnProperty.call(groups, sid)) continue;
        for (const bullet of list(groups[sid])) add('이력서 · 경험 불릿', bullet, sid);
      }
      break;
    }
    case 'v3-portfolio-patch':
      add('포트폴리오 · 제목', draft.title);
      add('포트폴리오 · 부제', draft.subtitle);
      for (const value of list(draft.slides)) {
        const slide = asData(value);
        if (!slide || omitted(slide)) continue;
        const sid = sourceId(slide.source_id);
        if (excluded.has(sid)) continue;
        const label = slide.kind === 'cover' ? '표지' : slide.kind === 'closing' ? '마무리' : '슬라이드';
        // 자동으로 만든 빈 프로젝트 장은 제출본에서 건너뛴다.
        if (label === '슬라이드' && slide.auto_empty === true) {
          const printable = [slide.subtitle, slide.metric, slide.decision, slide.image_url, slide.ref_pdf_name,
            ...list(slide.bullets), ...list(slide.tags)].some(text => typeof text === 'string' && text.trim());
          if (!printable) continue;
        }
        add(label + ' · 제목', slide.title, sid);
        add(label + ' · 부제', slide.subtitle, sid);
        if (label === '표지') continue;
        add(label + ' · 대표 성과', slide.metric, sid);
        add(label + ' · 핵심 선택', slide.decision, sid);
        for (const bullet of list(slide.bullets)) add(label + ' · 핵심 줄', bullet, sid);
        add(label + ' · 그림 설명', slide.image_caption, sid);
      }
      break;
    case 'v3-record-patch':
      add('한 줄 소개', draft.headline);
      add('요약', draft.summary);
      for (const value of list(draft.entries)) {
        const entry = asData(value);
        if (!entry || omitted(entry)) continue;
        const sid = sourceId(entry.source_id);
        if (excluded.has(sid)) continue;
        for (const [key, label] of RECORD_FIELDS) add(label, entry[key], sid);
      }
      break;
  }
  return lines;
}
