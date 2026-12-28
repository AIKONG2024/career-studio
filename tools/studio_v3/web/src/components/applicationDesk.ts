import type { TargetBrief } from '../types';
import type { NewTargetDraft } from '../utils/newTargetDraft';

export type RegistrationMethod = 'url' | 'manual' | 'paste';

export function isArchivedTarget(target: TargetBrief & { archived?: boolean }): boolean {
  return Boolean(target.archived || target.stage === '지원완료');
}

export function partitionApplications(targets: TargetBrief[]) {
  const active: TargetBrief[] = [];
  const archived: TargetBrief[] = [];
  let recent: TargetBrief | undefined;
  for (const target of targets) {
    if (isArchivedTarget(target)) {
      archived.push(target);
    } else {
      active.push(target);
      if (!recent || (target.updated_at || target.created_at) > (recent.updated_at || recent.created_at)) {
        recent = target;
      }
    }
  }
  return { recent, active: active.filter(target => target !== recent), archived };
}

export function companyMonogram(company: string): string {
  const letters = company.normalize('NFC').replace(/주식회사|㈜|\(\s*주\s*\)/g, '').match(/[\p{L}\p{N}]/gu) || [];
  return Array.from(letters.slice(0, 2).join('').toLocaleUpperCase('ko-KR')).slice(0, 2).join('');
}

export function applicationLevelLabel(level: TargetBrief['application_level']): string {
  if (level === 'entry') return '신입';
  if (level === 'experienced') return '경력';
  return '미정';
}

export function applicationDeadline({ deadline, dday }: Pick<TargetBrief, 'deadline' | 'dday'>) {
  const date = (deadline || '').trim();
  if (!date) return { label: '미정', date: '' };
  if (dday == null || /상시|수시|채용\s*시/.test(date)) return { label: date, date: '' };
  if (dday < 0) return { label: '마감 지남', date, tone: 'past' };
  if (dday === 0) return { label: '오늘 마감', date, tone: 'soon' };
  return { label: `D-${dday}`, date, tone: dday <= 7 ? 'soon' : undefined };
}

interface BriefProgress {
  cover_summary?: { total: number; done: number; writing: number; over: number };
  cover_progress?: { status: string }[];
}

export function applicationProgress(target: TargetBrief & BriefProgress) {
  if (isArchivedTarget(target)) return { label: '보관됨', tone: 'stored' };
  const items = Array.isArray(target.cover_progress) ? target.cover_progress : [];
  const { total, done, writing, over } = target.cover_summary ?? {
    total: items.length,
    done: items.filter(item => item?.status === 'done').length,
    writing: items.filter(item => item?.status === 'writing').length,
    over: items.filter(item => item?.status === 'over').length,
  };
  if (over > 0) return { label: '글자 수 초과', tone: 'review' };
  if (total > 0 && done === total) return { label: '자소서 작성 완료', tone: 'ready' };
  if (total > 0 && (done > 0 || writing > 0)) {
    return { label: `작성 중 · ${done}/${total}문항`, tone: 'writing' };
  }
  if (target.has_intel) return { label: '기업 분석 완료', tone: 'ready' };
  return { label: '분석 대기', tone: 'waiting' };
}

export function registrationMethod(
  draft: Pick<NewTargetDraft, 'sending' | 'showManual' | 'pastedText' | 'pasteConfirm' | 'url'>,
): RegistrationMethod {
  const pending = draft.sending?.mode;
  if (pending) return pending === 'paste-confirm' ? 'paste' : pending;
  if (draft.pasteConfirm) return 'paste';
  if (draft.showManual) return 'manual';
  if (draft.url.trim()) return 'url';
  return draft.pastedText.trim() ? 'paste' : 'url';
}
