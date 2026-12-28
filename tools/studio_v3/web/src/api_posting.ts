import { BASE, enc, req } from './api';
import type { FromUrlPayload } from './api_target_extra';
import type { TargetItem } from './types';
import type { PostingRole } from './components/intelligence/PostingReview';

export interface PostingSource {
  text: string;
  extra: string;
  extra_for: string;
  role_hint: string;
  title: string;
  selected_id: string;
  manual_checked?: boolean;
}

export interface PostingPreview extends PostingSource {
  url: string;
  company: string;
  role: string;
  roles: PostingRole[];
  common: string;
  deadline: string;
  questions_raw: string;
  warnings: string[];
  ocr_chars: number;
  extra_conflict?: boolean;
  needs_scope?: boolean;
}

export const postingApi = {
  reopen: (id: string, signal: AbortSignal) =>
    req<PostingSource & { updated_at: string; has_previous: boolean }>('GET', '/targets/' + enc(id) + '/posting', undefined, signal),
  preview: (source: PostingSource, url: string, fetchUrl: boolean, signal: AbortSignal) =>
    req<PostingPreview>('POST', '/postings/preview', { ...source, url, fetch_url: fetchUrl }, signal),
  save: (input: FromUrlPayload, source: PostingSource, target?: TargetItem) =>
    target
      ? req<TargetItem>('PUT', '/targets/' + enc(target.id) + '/posting', {
          company: input.company, role: input.role, url: input.url, deadline: input.deadline,
          expected_updated_at: target.updated_at, posting_review: source,
        })
      : req<TargetItem>('POST', '/targets', { ...input, posting_review: source }),
  undo: (target: TargetItem) =>
    req<TargetItem>('PUT', '/targets/' + enc(target.id) + '/posting', {
      undo: true, expected_updated_at: target.updated_at,
    }),
  async image(file: File, signal: AbortSignal): Promise<{text: string; warnings: string[]}> {
    const res = await fetch(BASE + '/postings/image', {
      method: 'POST', signal, body: file,
      headers: { 'Content-Type': 'application/octet-stream', 'X-Jaso-Studio': '1' },
    });
    const data = await res.json();
    if (!res.ok) throw new Error(typeof data.error === 'string' ? data.error : '이미지를 읽지 못했어요.');
    return data;
  },
};
