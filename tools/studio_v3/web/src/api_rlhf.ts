import { enc, req } from './api';
import type { RlhfProfile } from './types';

export interface StyleProfileRule {
  id: string;
  category: 'stat' | 'highlight' | 'contrast' | 'draft';
  label: string;
  default_text: string;
  text: string;
  enabled: boolean;
  customized: boolean;
  basis: string;
}

export interface StyleProfileMemo {
  item_key: string;
  polarity: 'good' | 'bad';
  text: string;
  enabled: boolean;
  company: string;
  role_group: string;
}

export interface CorpusReviewPatch {
  rating?: '' | 'like' | 'dislike' | 'skip';
  /** 문장 하나의 표시만 켜고 꺼요 */
  mark?: { sent_idx: number; tag: string; on: boolean };
  note?: string;
}

export interface StyleProfilePrefs {
  disabled_rules: string[];
  custom_rule_texts: Record<string, string>;
  disabled_memos: string[];
}

export interface ExtendedRlhfProfile extends RlhfProfile {
  rules?: StyleProfileRule[];
  memos?: StyleProfileMemo[];
  prefs?: StyleProfilePrefs;
  corpus: RlhfProfile['corpus'] & {
    min_likes_needed?: number;
    top_bad_highlight_tags?: { name: string; count: number }[];
  };
}

export const rlhfExtraApi = {
  getProfile: () => req<ExtendedRlhfProfile>('GET', '/rlhf/profile'),
  saveProfilePrefs: (patch: Partial<StyleProfilePrefs>) =>
    req<ExtendedRlhfProfile>('PUT', '/rlhf/profile-prefs', patch),
  updateCorpusMemo: (itemKey: string, note: string) =>
    req<{
      item_key: string;
      rating: '' | 'like' | 'dislike' | 'skip';
      highlights: any[];
      note: string;
      updated_at: string;
    }>('PUT', `/rlhf/corpus/${enc(itemKey)}/memo`, { note }),
};

export function formatYearSeason(passYear?: number | null, season?: string | null): string {
  const s = (season || '').trim();
  const y = passYear && passYear > 0 ? String(passYear) : '';
  if (s && y && s.includes(y)) return s;
  if (y && s) return `${y}년 ${s}`;
  if (y) return `${y}년`;
  if (s) return s;
  return '시기 미상';
}
