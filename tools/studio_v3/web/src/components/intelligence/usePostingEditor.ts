import { useEffect, useRef, useState } from 'react';
import { ApprovalCancelledError, ConflictError } from '../../api';
import { postingApi, type PostingPreview, type PostingSource } from '../../api_posting';
import type { PostingSession } from '../../utils/postingSession';
import { startLocalJob } from '../../utils/localActivity';
import { registerSaveGuard } from '../../utils/saveGuard';
import { companyDiffers, initialPosting, joinText, roleFields, scopeAfterChoice, selectedText, selectCandidate, sourceOf } from './postingModel';

type Stage = 'loading' | 'reading' | 'parsing' | 'saving' | 'restoring' | '';
type Fields = 'role' | 'company' | 'deadline' | 'questions';
const progress = {
  loading: '저장한 공고를 여는 중', reading: '공고 페이지와 이미지를 읽는 중',
  parsing: '직무와 담당 업무를 구분하는 중', saving: '공고를 저장하는 중', restoring: '이전 공고로 되돌리는 중',
};

/** 전송 요청과 로컬 파싱을 나눈다. 타이핑은 공고 사이트나 AI를 부르지 않는다. */
export function usePostingEditor(session: PostingSession) {
  const { input, target } = session;
  const [source, setSource] = useState(() => initialPosting(session));
  const [hasOriginal, setHasOriginal] = useState(Boolean(source.text.trim()));
  const [url, setUrl] = useState(target?.url || input.url || '');
  const [boundUrl, setBoundUrl] = useState(url.trim());
  const [data, setData] = useState<PostingPreview>();
  const [notice, setNotice] = useState('');
  const [failure, setFailure] = useState('');
  const [stage, setStage] = useState<Stage>('loading');
  const [hasPrevious, setHasPrevious] = useState(false);
  const [conflict, setConflict] = useState(false);
  const [dirty, setDirty] = useState(false);
  const [manualChecked, setManualChecked] = useState(false);
  const [differentCompany, setDifferentCompany] = useState('');
  const [companyChecked, setCompanyChecked] = useState(false);
  const [textEdited, setTextEdited] = useState(false);
  const [readingImage, setReadingImage] = useState(false);
  const [editing, setEditing] = useState(Boolean(session.images || (!target && !session.fetchUrl && !input.posting_text)));
  const [fields, setFields] = useState({
    role: target?.role || input.role || '', company: target?.company || input.company || '',
    deadline: target?.deadline || input.deadline || '', questions: input.questions_raw || '',
  });
  const companyFixed = Boolean(target && !['', '새 기업', '회사 미정', '회사미정'].includes(target.company));
  const entered = useRef(new Set<Fields>());
  const lastRole = useRef('');
  const active = useRef<AbortController>();
  const initialized = useRef(false);
  const saving = useRef(false);
  const [revision, setRevision] = useState(0);
  const working = stage === 'loading' || stage === 'reading' || stage === 'saving' || stage === 'restoring';
  const currentRole = data?.roles.find(r => r.id === source.selected_id);
  const selected = data ? selectedText(data, currentRole) : '';
  const extraMismatch = Boolean(source.extra.trim() && source.extra_for && source.extra_for !== 'common' && currentRole?.id !== source.extra_for);
  const urlChanged = boundUrl !== url.trim() && Boolean(url.trim());
  const [missing, destination] = conflict ? ['다른 창에서 저장한 지원서를 다시 열어 주세요.', '']
    : urlChanged ? ['새 주소에서 공고를 읽거나 출처로만 저장해 주세요.', '.pw-url input']
    : !data || !(source.text.trim() || source.extra.trim()) ? ['공고 글이나 이미지를 추가해 주세요.', '#pw-edit textarea']
    : differentCompany && !companyChecked ? ['같은 회사의 공고인지 확인해 주세요.', '.pw-notice input']
    : data.roles.length && !currentRole ? ['지원할 직무를 선택해 주세요.', '.pr-roles input, .pr-find input']
    : data.needs_scope ? ['추가한 내용이 해당하는 곳을 선택해 주세요.', '#pw-edit select']
    : data.extra_conflict ? ['다른 직무가 포함된 추가 내용을 확인해 주세요.', '#pw-edit textarea']
    : extraMismatch ? ['추가한 내용이 지금 선택한 직무의 것인지 확인해 주세요.', '#pw-edit select']
    : !fields.company.trim() ? ['회사 이름을 확인해 주세요.', '.pw-fields input[name=company]']
    : !fields.role.trim() ? ['지원 직무를 적어 주세요.', '.pw-fields input[name=role]']
    : !data.roles.length && !manualChecked ? ['지원 직무와 공통 내용만 남았는지 확인해 주세요.', '.pw-manual:not(.pw-notice) input'] : ['', ''];

  useEffect(() => registerSaveGuard('posting-workspace', {
    isDirty: () => dirty, keptOnMove: true, place: '공고 보완 내용',
    isStreaming: () => Boolean(stage || readingImage),
  }), [dirty, stage, readingImage]);

  function edit(field: Fields, value: string) {
    entered.current.add(field);
    setFields(f => ({ ...f, [field]: value }));
    setDirty(true);
  }
  function update(change: Partial<PostingSource> | ((prev: PostingSource) => Partial<PostingSource>)) {
    setManualChecked(false);
    if (typeof change !== 'function' && 'text' in change) setTextEdited(true);
    setDirty(true);
    setFailure('');
    setSource(prev => ({ ...prev, ...typeof change === 'function' ? change(prev) : change }));
    setStage('parsing');
    setRevision(n => n + 1);
    active.current?.abort();
  }
  function choose(id: string) {
    const choice = data?.roles.find(r => r.id === id);
    if (!data || !choice || id === source.selected_id) return;
    lastRole.current = choice.name;
    entered.current.delete('role');
    const details = roleFields(data, choice);
    const scope = scopeAfterChoice(source, data, id);
    if (data.needs_scope) update({selected_id: id, extra_for: scope});
    else setSource(s => ({ ...s, selected_id: id, extra_for: scope }));
    setFields(f => ({
      ...f, role: choice.name,
      deadline: entered.current.has('deadline') || input.deadline ? f.deadline : details.deadline,
      questions: entered.current.has('questions') || input.questions_raw ? f.questions : details.questions,
    }));
    if (source.extra.trim() && scope && scope !== 'common' && scope !== id) setEditing(true);
    setDirty(true);
  }
  function accept(next: PostingPreview, prev: PostingSource, fetched: boolean, opening: boolean) {
    const selectedRole = selectCandidate(next.roles, prev.selected_id, lastRole.current);
    const pick = selectedRole?.id || '';
    const details = roleFields(next, selectedRole);
    lastRole.current = selectedRole?.name || '';
    // 자동 판독 결과는 사용자가 쓰고 있는 칸을 덮어쓰지 않는다.
    setFields(f => {
      const role = next.roles.length > 1 ? selectedRole?.name || ''
        : entered.current.has('role') || (opening && f.role && !fetched) ? f.role
        : selectedRole?.name || next.role || f.role;
      return {
        role,
        company: companyFixed || entered.current.has('company') || (f.company && !fetched) || (!target && input.company)
          ? f.company : next.company || (companyFixed ? f.company : ''),
        deadline: entered.current.has('deadline') || (target && opening && !fetched) || (!target && input.deadline)
          ? f.deadline : details.deadline || (next.roles.length > 1 && prev.selected_id !== pick ? '' : f.deadline),
        questions: entered.current.has('questions') || input.questions_raw ? f.questions : details.questions,
      };
    });
    if (fetched) {
      setHasOriginal(true);
      setManualChecked(false);
      setTextEdited(false);
      setCompanyChecked(false);
      setDifferentCompany(companyFixed && target && companyDiffers(target.company, next.company) ? next.company : '');
      setNotice(next.ocr_chars ? '이미지에서 ' + next.ocr_chars.toLocaleString() + '자를 읽었어요.' : '');
      if (!next.roles.length || next.ocr_chars) setEditing(true);
    }
    setData(next);
    // 직무를 고른 다음 보완한 업무가 원문의 마지막 직무로 붙지 않도록 한다.
    const defaultScope = (opening || fetched || prev.selected_id !== pick) && !prev.extra.trim();
    setSource({ ...prev, ...(fetched ? sourceOf(next) : {}), selected_id: pick,
      extra_for: defaultScope ? pick : prev.extra_for });
    if (!next.roles.length || next.extra_conflict || next.needs_scope ||
        (prev.extra.trim() && prev.extra_for && prev.extra_for !== 'common' && prev.extra_for !== pick)) setEditing(true);
  }

  async function read(fetchUrl: boolean, opening = false) {
    if (saving.current) return;
    const token = new AbortController();
    active.current?.abort();
    active.current = token;
    const { signal } = token;
    const stage: Stage = fetchUrl ? 'reading' : opening ? 'loading' : 'parsing';
    setStage(stage);
    setFailure('');
    const done = stage === 'parsing' ? undefined : startLocalJob({
      label: progress[stage], where: target
        ? { space: 'targets', targetId: target.id, targetStep: 'dashboard' } : undefined,
    });
    let raw = source;
    try {
      if (target && opening) {
        const saved = await postingApi.reopen(target.id, signal);
        if (signal.aborted) return;
        if (saved.updated_at !== target.updated_at) {
          setConflict(true);
          setFailure('지원서를 연 뒤 저장 내용이 달라졌어요. 닫고 다시 확인해 주세요.');
          return;
        }
        setHasPrevious(saved.has_previous);
        raw = sourceOf(saved);
        setHasOriginal(Boolean(raw.text));
        setSource(raw);
        lastRole.current = target.role;
      }
      let next: PostingPreview;
      if (fetchUrl) {
        try {
          next = await postingApi.preview(raw, url.trim(), true, signal);
          if (signal.aborted) return;
          setBoundUrl(url.trim());
          accept(next, raw, true, opening);
          return;
        } catch (err) {
          if (signal.aborted) return;
          setNotice(err instanceof ApprovalCancelledError ? '주소를 열지 않았어요. 글이나 이미지로 공고를 보완할 수 있어요.'
            : (err as Error).message || '주소에서 공고를 읽지 못했어요.');
          setEditing(true);
          if (data) return;
        }
      }
      if (raw.text.trim() || raw.extra.trim()) {
        next = await postingApi.preview(raw, boundUrl, false, signal);
        if (!signal.aborted) accept(next, raw, false, opening);
      } else if (!signal.aborted) {
        setData(undefined);
        setEditing(true);
      }
    } catch (err) {
      if (!signal.aborted) {
        setFailure((err as Error).message || '공고를 확인하지 못했어요.');
        setData(undefined);
        setEditing(true);
      }
    } finally {
      done?.();
      if (active.current === token) {
        active.current = undefined;
        if (!signal.aborted) setStage('');
      }
    }
  }
  useEffect(() => {
    // 개발 모드에서 마운트가 두 번 점검돼도 주소는 한 번만 읽는다.
    const timer = window.setTimeout(() => {
      initialized.current = true;
      void read(Boolean(session.fetchUrl), true);
    }, 0);
    return () => { window.clearTimeout(timer); active.current?.abort(); };
  }, []);
  useEffect(() => {
    if (!initialized.current || !revision || readingImage) return;
    const timer = window.setTimeout(() => { void read(false); }, 300);
    return () => window.clearTimeout(timer);
  }, [revision, readingImage]);

  async function commit(research: boolean, undo = false) {
    if (saving.current || stage || readingImage || conflict || (!undo && missing)) return;
    saving.current = true;
    setStage(undo ? 'restoring' : 'saving');
    setFailure('');
    try {
      const saved = undo && target ? await postingApi.undo(target)
        : await postingApi.save({
          url: url.trim(), company: fields.company.trim(), role: fields.role.trim(), deadline: fields.deadline.trim(),
          questions_raw: fields.questions, application_level: input.application_level || '',
          user_research_notes: input.user_research_notes || '',
        }, { ...sourceOf(source), manual_checked: manualChecked }, target);
      session.finish({ target: saved, research });
    } catch (err) {
      saving.current = false;
      if (err instanceof ConflictError) setConflict(true);
      setFailure((err as Error).message || '공고를 저장하지 못했어요.');
      setStage('');
    }
  }
  function addImage(text: string) {
    update(prev => ({ extra: joinText(prev.extra, text) }));
  }
  return {
    fields, edit, source, update, currentRole, data, selected, missing, destination, hasPrevious, hasOriginal, extraMismatch, dirty,
    manualChecked, setManualChecked, differentCompany, companyChecked, setCompanyChecked, textEdited,
    commit, choose, url, setUrl: (value: string) => { setUrl(value); setDirty(true); setFailure(''); },
    urlChanged, bindUrl: () => setBoundUrl(url.trim()), companyFixed,
    read, readingImage, setReadingImage, addImage, editing, setEditing, notice, failure, conflict,
    busy: Boolean(stage || readingImage), locked: working || readingImage,
    saving: stage === 'saving' || stage === 'restoring', status: stage && progress[stage],
  };
}
