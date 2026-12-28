import { useEffect, useRef, useState, useSyncExternalStore, type KeyboardEvent } from 'react';
import { ArrowRight, FileText, RefreshCw, RotateCcw, X } from 'lucide-react';
import { postingApi } from '../../api_posting';
import { useApprovalWaiting } from '../../utils/approvalState';
import { getPosting, subscribePosting, type PostingSession } from '../../utils/postingSession';
import { Activity } from '../motion/Activity';
import { PostingAttachments } from './PostingAttachments';
import { PostingReview } from './PostingReview';
import { changes } from './postingModel';
import { usePostingEditor } from './usePostingEditor';
import './PostingWorkspace.css';

function Compare({ before, after }: {before: string; after: string}) {
  const { removed, added, reordered } = changes(before, after);
  return <details className="pw-details">
    <summary>{reordered ? '본문의 순서가 달라졌어요' : removed.length || added.length
      ? '변경 비교 · 추가 ' + added.length + '줄, 빠진 내용 ' + removed.length + '줄'
      : '현재 원문과 같은 내용이에요'}</summary>
    <div className="pw-compare">
      <div><b>이전 공고</b><pre tabIndex={0}>{removed.join('\n') || (reordered ? before : '빠진 내용 없음')}</pre></div>
      <div><b>새 공고</b><pre tabIndex={0}>{added.join('\n') || (reordered ? after : '추가 내용 없음')}</pre></div>
    </div>
  </details>;
}

const focusables = 'button:not(:disabled), input:not([type=hidden]):not(:disabled), select:not(:disabled), textarea:not(:disabled), summary, [tabindex="0"]';

function Editor({ session }: {session: PostingSession}) {
  const { target } = session;
  const editor = usePostingEditor(session);
  const { fields, edit, source, currentRole, selected, data, busy, locked, saving, status, missing, update } = editor;
  const [confirm, setConfirm] = useState<'leave' | 'undo' | 'replace' | ''>('');
  const previous = useRef<HTMLElement | null>(null);
  const dialog = useRef<HTMLDivElement>(null);
  const approval = useApprovalWaiting();
  const [elapsed, setElapsed] = useState(0);
  useEffect(() => {
    previous.current = document.activeElement as HTMLElement | null;
    dialog.current?.focus({preventScroll: true});
    return () => { if (previous.current?.isConnected) previous.current.focus({preventScroll: true}); };
  }, []);
  useEffect(() => {
    if (!status || approval) return;
    const since = Date.now();
    setElapsed(0);
    const timer = window.setInterval(() => setElapsed(Math.floor((Date.now() - since) / 1000)), 1000);
    return () => window.clearInterval(timer);
  }, [status, approval]);

  function close() {
    if (saving) return;
    if (confirm) { setConfirm(''); return; }
    if (editor.dirty || editor.readingImage) setConfirm('leave');
    else session.finish(null);
  }
  function trap(e: KeyboardEvent) {
    if (e.key === 'Escape' && !e.nativeEvent.isComposing) {
      e.stopPropagation();
      e.preventDefault();
      close();
    }
    if (e.key !== 'Tab') return;
    const buttons = [...(dialog.current?.querySelectorAll<HTMLElement>(focusables) || [])]
      .filter(item => item.getClientRects().length && !item.closest('[inert]'));
    const first = buttons[0], last = buttons[buttons.length - 1];
    if (!first) { e.preventDefault(); return; }
    if (e.shiftKey && (document.activeElement === first || document.activeElement === dialog.current)) {
      e.preventDefault(); last.focus();
    } else if (!e.shiftKey && document.activeElement === last) {
      e.preventDefault(); first.focus();
    }
  }
  function reread() {
    if (editor.textEdited && source.text.trim()) setConfirm('replace');
    else void editor.read(true);
  }
  function goToMissing() {
    const selector = editor.destination;
    if (!selector) return;
    if (selector.startsWith('#pw-edit')) editor.setEditing(true);
    requestAnimationFrame(() => {
      const field = dialog.current?.querySelector<HTMLElement>(selector);
      field?.focus({ preventScroll: true });
      field?.scrollIntoView({ block: 'center', inline: 'nearest' });
    });
  }
  const changed = target && Boolean(selected) && (target.posting_text !== selected || target.role !== fields.role
    || target.url !== editor.url.trim() || target.company !== fields.company);
  const showFields = Boolean(data || editor.editing || !busy);
  const oldDeadline = target?.deadline && target.deadline !== fields.deadline;
  const oldRole = target?.role && fields.role && target.role !== fields.role;
  const hasExtra = Boolean(source.extra.trim());
  return (
    <div className="pw-backdrop" onKeyDown={trap}>
      <div className="pw-dialog" ref={dialog} role="dialog" aria-modal="true" aria-labelledby="pw-title" tabIndex={-1}>
        <header className="pw-header">
          <div>
            <p className="pw-kicker">{target ? '기업 조사 · ' + target.company : '새 지원서'}</p>
            <h2 id="pw-title">{target ? '공고와 지원 직무 확인' : '어떤 일을 맡는 자리인가요?'}</h2>
          </div>
          <button type="button" className="pw-btn pw-close" disabled={saving} aria-label="공고 확인 닫기" onClick={close}><X size={20} /></button>
        </header>
        <div className="pw-body" {...(confirm ? { inert: '' } : {})}>
          <div className="pw-url">
            <label className="pw-field">채용 공고 주소
              <input type="url" placeholder="https:// · 선택" maxLength={2000}
                disabled={locked} value={editor.url} onChange={e => editor.setUrl(e.target.value)}
                onKeyDown={e => { if (e.key === 'Enter' && !e.nativeEvent.isComposing && !busy && editor.url.trim()) reread(); }} />
            </label>
            <button type="button" className="pw-btn" disabled={busy || !editor.url.trim()} onClick={reread}>
              <RefreshCw size={16} />{editor.url && !editor.urlChanged && (data || target) ? '공고 다시 읽기' : '공고 읽기'}</button>
          </div>
          {editor.urlChanged && <button type="button" className="pw-text" disabled={busy} onClick={editor.bindUrl}>
            이 주소를 직접 입력한 공고의 출처로만 저장</button>}
          {editor.notice && <p className="pw-notice" role="status">{editor.notice}</p>}
          {editor.differentCompany && <label className="pw-manual pw-notice">
            <input type="checkbox" checked={editor.companyChecked} disabled={busy}
              onChange={e => editor.setCompanyChecked(e.target.checked)} />
            공고에서 읽은 ‘{editor.differentCompany}’와 지원서의 ‘{target?.company}’가 같은 회사임을 확인했어요.
          </label>}
          {data && <PostingReview roles={data.roles} common={data.common} selectedId={source.selected_id}
            disabled={busy} onSelect={editor.choose} warnings={data.warnings} />}
          {showFields && <>
            <section className="pw-supplement">
              <button className="pw-toggle" type="button" aria-expanded={editor.editing} aria-controls="pw-edit"
                onClick={() => editor.setEditing(!editor.editing)}>
                <FileText size={17} /><b>{editor.hasOriginal ? '빠진 글·이미지 추가' : '공고 글·이미지 입력'}</b>
                {hasExtra && <small>{source.extra.length.toLocaleString()}자</small>}
                <span>{editor.editing ? '접기' : editor.hasOriginal ? '원문도 수정' : '펼치기'}</span>
              </button>
              <div id="pw-edit" hidden={!editor.editing}>
                <div className="pw-edit">
                  <p>공개된 공고 내용만 넣어 주세요. 이미지는 이 Mac에서 글자를 읽은 뒤 보관하지 않고, AI에는 확인한 글만 보내요.</p>
                  <PostingAttachments disabled={locked} read={postingApi.image} onBusy={editor.setReadingImage} onAdd={editor.addImage} />
                  {Boolean((source.text.trim() && data?.roles.length) || source.extra_for) && (
                    <label className="pw-field">추가 내용이 해당하는 곳
                      <select value={source.extra_for} disabled={locked} onChange={e => update({ extra_for: e.target.value })}>
                        <option value="">전체 공고에서 직무 찾기</option>
                        <option value="common">모든 직무에 공통 적용</option>
                        {source.extra_for && source.extra_for !== 'common' && source.extra_for !== currentRole?.id &&
                          <option value={source.extra_for}>{data?.roles.find(r => r.id === source.extra_for)?.name || '이전 직무'} · 선택 확인</option>}
                        {currentRole && <option value={currentRole.id}>{currentRole.name} 직무에만 추가</option>}
                      </select>
                    </label>)}
                  <label className="pw-field">{editor.hasOriginal ? '추가한 글과 이미지에서 읽은 내용' : '공고 본문 · 이미지에서 읽은 글도 여기서 고칠 수 있어요'}
                    <textarea rows={hasExtra || !editor.hasOriginal ? 6 : 3} maxLength={40000} disabled={locked} value={source.extra}
                      placeholder={editor.hasOriginal ? '사이트에서 읽지 못한 모집 직무나 담당 업무, 필수·우대 조건을 붙여 넣으세요.'
                        : '공고를 붙여 넣거나 이미지를 추가하세요. 여러 직무라면 직무명과 담당 업무를 줄을 나눠 적어 주세요.'}
                      onChange={e => update({ extra: e.target.value })} />
                  </label>
                  {source.extra_for && hasExtra && !editor.extraMismatch && !data?.extra_conflict && <p className="pw-notice">
                    {source.extra_for === 'common' ? '공통 사항으로 모든 직무에 적용합니다.' : '추가한 글을 ' + currentRole?.name + '의 업무와 함께 조사합니다.'}
                  </p>}
                  {editor.hasOriginal && <label className="pw-field">공고 원문 · {source.text.length.toLocaleString()}자
                    <textarea rows={6} value={source.text} maxLength={120000} disabled={locked}
                      placeholder="공고를 붙여 넣으세요. 여러 직무라면 ‘직무명’ 다음 줄에 ‘담당 업무’를 적어 주세요."
                      onChange={e => update({ text: e.target.value })} />
                  </label>}
                </div>
              </div>
            </section>
            <div className="pw-fields">
              <label className="pw-field">회사 이름
                <input name="company" required disabled={locked || editor.companyFixed} maxLength={200} value={fields.company}
                  placeholder="정확한 회사명" onChange={e => edit('company', e.target.value)} />
              </label>
              <label className="pw-field">지원 직무
                <input name="role" required disabled={locked || Boolean(data && data.roles.length > 1)}
                  value={fields.role} maxLength={200} placeholder={data?.roles.length ? '위에서 직무 선택' : '공고의 직무명'}
                  onChange={e => edit('role', e.target.value)} />
                {oldRole && <small>이전 직무 · {target?.role}</small>}
              </label>
              <label className="pw-field">마감일
                <input disabled={locked} maxLength={120} value={fields.deadline}
                  placeholder="YYYY-MM-DD 또는 상시채용" onChange={e => edit('deadline', e.target.value)} />
                {oldDeadline && <small>이전 마감 · {target?.deadline}</small>}
              </label>
            </div>
            {data && !data.roles.length && <label className="pw-manual">
              <input type="checkbox" checked={editor.manualChecked} disabled={busy}
                onChange={e => editor.setManualChecked(e.target.checked)} />
              지원할 직무와 공통 내용만 남았는지 원문을 확인했어요.
            </label>}
            {!target && <details className="pw-details">
              <summary>자소서 문항 {fields.questions.trim() ? '확인' : '추가'} · 선택</summary>
              <textarea aria-label="자소서 문항" rows={4} maxLength={120000} value={fields.questions}
                disabled={locked} placeholder="한 줄에 한 문항씩 적어 주세요." onChange={e => edit('questions', e.target.value)} />
            </details>}
            {selected && <>
              {target && <Compare before={target.posting_text || ''} after={selected} />}
              <details className="pw-details">
                <summary>조사에 쓸 공고 보기 · {selected.length.toLocaleString()}자</summary>
                <pre tabIndex={0}>{selected}</pre>
                <p>선택한 직무와 공통 부분, 보완한 공고 글을 사용합니다. 기업 분석에는 앞 24,000자까지 들어가요.</p>
              </details>
              {selected.length > 24000 && <p className="pw-notice">기업 분석에 쓸 수 있는 24,000자를 넘었어요. 중요한 내용은 앞에 남겨 주세요.</p>}
            </>}
            {target && editor.hasPrevious && <button type="button" className="pw-text" disabled={busy || editor.conflict} onClick={() => setConfirm('undo')}>
              <RotateCcw size={15} /> 직전 공고와 분석으로 되돌리기</button>}
          </>}
        </div>
        <footer className="pw-footer">
          {confirm ? <div className="pw-confirm" role="alert">
            <span>{confirm === 'undo' ? '직전 공고와 당시 분석으로 돌아갈까요? 저장하지 않은 수정은 사라져요.'
              : confirm === 'replace' ? '주소에서 다시 읽으면 직접 고친 원문이 바뀝니다. 추가한 글은 유지해요.'
              : '저장하지 않은 공고 수정 내용을 닫을까요?'}</span>
            <div className="pw-actions">
              <button className="pw-btn" type="button" autoFocus onClick={() => setConfirm('')}>계속 확인</button>
              <button className="pw-btn pw-primary" type="button" onClick={() => {
                setConfirm('');
                if (confirm === 'undo') void editor.commit(false, true);
                else if (confirm === 'replace') void editor.read(true);
                else session.finish(null);
              }}>{confirm === 'undo' ? '되돌리기' : confirm === 'replace' ? '다시 읽기' : '저장하지 않고 닫기'}</button>
            </div>
          </div> : <>
            <div className="pw-status">
              {editor.failure ? <span role="alert">{editor.failure}</span>
                : status && !approval ? <Activity label={status + (elapsed > 1 ? ' · ' + elapsed + '초' : '')} />
                : editor.readingImage ? '이미지를 읽고 있어요.'
                : editor.destination && !busy ? <button type="button" className="pw-jump" onClick={goToMissing}>
                    {missing} <ArrowRight size={14} aria-hidden="true" /></button>
                : missing || (changed && target?.intel ? '직전 분석은 따로 보관합니다. 서류와 경험은 유지해요.'
                  : '저장만 하면 AI 조사를 시작하지 않아요.')}
            </div>
            <div className="pw-actions">
              <button type="button" className="pw-btn pw-cancel" disabled={saving} onClick={close}>{target ? '이전 내용 유지' : '취소'}</button>
              <button type="button" className="pw-btn" disabled={busy || Boolean(missing)}
                onClick={() => void editor.commit(false)}>{target ? '변경 반영' : '저장만'}</button>
              <button type="button" className="pw-btn pw-primary" disabled={busy || Boolean(missing)}
                onClick={() => void editor.commit(true)}>이 직무로 기업 조사 <ArrowRight size={16} /></button>
            </div>
          </>}
        </footer>
      </div>
    </div>
  );
}

export function PostingWorkspace() {
  const session = useSyncExternalStore(subscribePosting, getPosting, () => null);
  return session ? <Editor key={session.key} session={session} /> : null;
}
