import React, { useEffect, useRef, useState } from 'react';
import { Check, ExternalLink, FileText, FileUp, Link2, Plus, TriangleAlert, X } from 'lucide-react';
import { addUserIntelFile, addUserIntelText, readUserIntelUrls } from '../api_target_extra';
import type { CollectedBundle } from '../types';
import { Activity } from './motion/Activity';
import { useApprovalWaiting } from '../utils/approvalState';
import { isViewing, notifyBgRunActivity, useBgRuns } from '../utils/bgRunsStore';
import { hasPasted, homeConfirmFor, setUrlRead, urlList, urlRead, type UrlRead, useUrlRead } from '../utils/urlReads';
import { urlReadSummary } from '../utils/urlReadSummary';
import type { BrowserName } from './ResearchAvailability';
import './TargetsExtra.css';

interface Props {
  targetId: string;
  company?: string;
  collected?: CollectedBundle | null;
  browser?: BrowserName;
  /** 바뀔 때마다 주소 갈래로 옮겨요. 다른 갈래에 쓰던 글은 그대로 둬요 */
  urlAsk?: number;
  disabled?: boolean;
  onAdded: () => Promise<void>;
  onNotify: (msg: string, isErr?: boolean) => void;
  onClose?: () => void;
}

/** '이 주소를 회사 공식 홈페이지로 확인'. 처음에는 꺼져 있고, 주소가 하나일 때만 고를 수 있어요.
 *  고른 주소(homeFor)와 지금 칸의 주소가 같아야 켜진 것으로 보여 주소를 바꾸면 저절로 꺼져요 */
export function HomeConfirm({ id, urls, homeFor, disabled, onPick }: {
  id: string;
  urls: string;
  homeFor: string;
  disabled: boolean;
  onPick: (url: string) => void;
}) {
  const list = urlList(urls);
  const single = list.length === 1 ? list[0] : '';
  return (
    <div className="user-intel-home">
      <label htmlFor={id}>
        <input
          id={id}
          type="checkbox"
          checked={homeConfirmFor(urls, homeFor)}
          disabled={disabled || !single}
          aria-describedby={`${id}-help`}
          onChange={(e) => onPick(e.target.checked ? single : '')}
        />
        이 주소를 회사 공식 홈페이지로 확인
      </label>
      <span id={`${id}-help`}>
        {single
          ? '고르면 페이지의 회사 이름과 본문을 확인한 뒤 저장하고, 다음에 자료를 새로 모을 때 이 주소부터 봐요.'
          : '주소를 하나만 넣었을 때 고를 수 있어요.'}
      </span>
    </div>
  );
}

export const UserIntelAdder: React.FC<Props> = ({
  targetId,
  company,
  collected,
  browser,
  urlAsk,
  disabled,
  onAdded,
  onNotify,
  onClose,
}) => {
  // 쓰던 글이 있으면 그 갈래로 열어요. 주소를 읽는 중이거나 못 본 결과가 있으면 그것이 먼저예요
  const [mode, setMode] = useState<'url' | 'text' | 'file'>(() => {
    const kept = urlRead(targetId);
    return hasPasted(kept) && !kept.busy && !kept.fresh ? 'text' : 'url';
  });
  const [file, setFile] = useState<File | null>(null);
  const [pasteErr, setErr] = useState('');
  // '공식 홈페이지로 확인'을 고른 그 주소. 이 칸에만 두어 닫거나 다른 지원할 곳으로 가면 꺼져요
  const [homeFor, setHomeFor] = useState('');
  const fileInputRef = useRef<HTMLInputElement>(null);
  const urlsRef = useRef<HTMLTextAreaElement>(null);
  const textRef = useRef<HTMLTextAreaElement>(null);
  const formRef = useRef<HTMLFormElement>(null);
  const submitRef = useRef<HTMLButtonElement>(null);
  const resultsRef = useRef<HTMLUListElement>(null);

  // 읽기는 이 칸을 닫거나 다른 화면에 있어도 이어져요. 칸마다 적은 글과 결과는 urlReads 에 둬요
  const scope = `target:${targetId}:read-url`;
  const read = useUrlRead(targetId, (r) => r);
  const { urls, results, title, url, text, saving } = read;
  const setRead = (patch: Partial<UrlRead>) => setUrlRead(targetId, patch);
  const { active, recent, cancelRun } = useBgRuns();
  const listed = active.find((r) => r.scope_key === scope);
  const run = read.busy || listed?.run_id !== read.runId ? listed : undefined;   // 방금 끝난 내 실행은 목록에 잠깐 더 남아 있어요
  // '그만두기'를 눌러도 열고 있던 페이지가 닫힐 때까지는 도는 중이에요
  const [cancelling, setCancelling] = useState('');
  const stopping = (Boolean(run) && cancelling === run?.run_id) || read.busy && !run && recent.some((r) => r.run_id === read.runId && r.status === 'cancelled');
  const reading = read.busy || Boolean(run);
  const busy = saving || (mode === 'url' && reading);
  const err = mode === 'url' ? read.err : pasteErr;

  const idPrefix = `user-intel-${targetId}`;

  useEffect(() => {
    if (!urlAsk) return;
    setMode('url');
    window.setTimeout(() => urlsRef.current?.focus({ preventScroll: true }), 0);
  }, [urlAsk]);

  useEffect(() => {
    if (read.busy && run) setRead({ runId: run.run_id });
  }, [read.busy, run?.run_id]);

  // 승인 창이 떠 있는 동안 확인이 지나가면 단계와 '그만두기'가 늦게 보여요. 실행이 보일 때까지 자주 물어요
  const approving = useApprovalWaiting(`target:${targetId}`) && read.busy && !run;
  const waiting = read.busy && !run && !stopping;
  useEffect(() => {
    if (!waiting) return;
    const timer = window.setInterval(notifyBgRunActivity, 700);
    return () => window.clearInterval(timer);
  }, [waiting]);

  useEffect(() => {
    if (read.fresh) setRead({ fresh: false });
  }, [read.fresh]);

  // 다 읽으면 초점을 결과로 옮겨요. 다른 곳을 보고 있으면 그대로 둬요
  const wasReading = useRef(false);
  useEffect(() => {
    const at = document.activeElement;
    if (wasReading.current && !reading && (!at || at === document.body || formRef.current?.contains(at))) {
      (results.length ? resultsRef : submitRef).current?.focus({ preventScroll: true });
    }
    wasReading.current = reading;
  }, [reading]);

  const fills = [
    { label: '회사 홈페이지 넣기', url: collected?.home_url },
    { label: 'IR 페이지 넣기', url: collected?.ir_url },
  ].filter((f, i, all) => f.url && all.findIndex((x) => x.url === f.url) === i) as { label: string; url: string }[];

  const readUrls = async () => {
    const list = urlList(urls);
    const home = homeConfirmFor(urls, homeFor);
    if (list.length === 0) {
      setRead({ err: '읽어 올 주소를 넣어 주세요.' });
      return;
    }
    setRead({ busy: true, err: '', results: [], runId: '' });
    setHomeFor('');   // 한 번 보낸 선택은 다음 읽기에 남기지 않아요
    try {
      const res = await readUserIntelUrls(targetId, list, home);
      const failed = res.results.filter((r) => !r.ok);
      setRead({ busy: false, fresh: true, runId: res.run_id, results: res.results, urls: failed.map((r) => r.url).join('\n') });
      const said = urlReadSummary(res.results);
      if (isViewing(scope)) onNotify(said.text, said.failed);   // 다른 화면에 있으면 뒤에서 끝난 작업 알림이 말해요
      if (said.failed) return;
    } catch (ex: any) {
      const declined = ex?.code === 'approval_cancelled';
      setRead(declined ? { busy: false } : { busy: false, fresh: true, err: ex?.message || '주소를 읽지 못했어요.' });
      if (declined) {
        onNotify('보내지 않았어요.');
        return;
      }
    }
    await onAdded().catch(() => undefined);   // 그만두기 전에 읽은 것이 있을 수 있어요
  };

  const pasteInstead = (address: string) => {
    setRead({ url: address });
    setMode('text');
    setErr('');
    window.setTimeout(() => textRef.current?.focus(), 0);
  };

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    if (busy || disabled) return;
    setErr('');

    if (mode === 'url') {
      await readUrls();
      return;
    }

    if (mode === 'text') {
      if (!text.trim()) {
        setErr('붙여 넣을 자료 내용을 입력해 주세요.');
        return;
      }
      if (url.trim() && !/^https?:\/\//i.test(url.trim())) {
        setErr('출처 주소는 http:// 또는 https://로 시작해야 해요.');
        return;
      }
      setRead({ saving: true });
      try {
        await addUserIntelText(targetId, {
          title: title.trim() || '내가 넣은 기업 자료',
          text: text.trim(),
          url: url.trim() || undefined,
        });
        // 글로 넣은 주소는 다시 읽을 목록에서 빼요
        const prev = urlRead(targetId);
        setRead({
          urls: prev.urls.split('\n').filter((u) => u.trim() !== url.trim()).join('\n'),
          results: prev.results.filter((r) => r.url !== url.trim()),
          title: '',
          url: '',
          text: '',
        });
        await onAdded();
        onNotify('직접 찾은 자료를 모아 둔 자료에 더했어요. 맞춰 보기와 기업 분석에 함께 써요.');
      } catch (ex: any) {
        const msg = ex?.message || '자료를 더하지 못했어요.';
        setErr(msg);
        onNotify(msg, true);
      } finally {
        setRead({ saving: false });
      }
      return;
    }

    if (!file) {
      setErr('올릴 파일을 먼저 골라 주세요.');
      return;
    }
    setRead({ saving: true });
    try {
      await addUserIntelFile(targetId, file, title.trim() || undefined);
      setRead({ title: '' });
      setFile(null);
      if (fileInputRef.current) fileInputRef.current.value = '';
      await onAdded();
      onNotify('올린 파일에서 글자를 뽑아 모아 둔 자료에 더했어요. 맞춰 보기와 기업 분석에 함께 써요.');
    } catch (ex: any) {
      const msg = ex?.message || '파일에서 글자를 뽑지 못했어요.';
      setErr(msg);
      onNotify(msg, true);
    } finally {
      setRead({ saving: false });
    }
  };

  return (
    <form ref={formRef} className="user-intel-box" onSubmit={handleSubmit} aria-label="내가 찾은 기업 자료 더하기">
      <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', gap: 8, flexWrap: 'wrap' }}>
        <div style={{ display: 'flex', flexDirection: 'column', gap: 2 }}>
          <strong style={{ fontSize: 13 }}>내가 찾은 기업 자료 더하기</strong>
          <span style={{ fontSize: 12, color: 'var(--soft)' }}>
            사업보고서·IR 자료·기사·메모를 더해 두면 '내가 넣은 자료'로 표시되고, 숫자 맞춰 보기와 기업 분석에 함께 쓰여요.
          </span>
        </div>
        {onClose && (
          <button
            type="button"
            className="fix4b-btn"
            onClick={onClose}
            aria-label="자료 더하기 닫기"
          >
            <X size={13} aria-hidden="true" /> 닫기
          </button>
        )}
      </div>

      <div style={{ display: 'flex', gap: 6, flexWrap: 'wrap' }} role="tablist" aria-label="자료 추가 방식">
        <button
          type="button"
          role="tab"
          aria-selected={mode === 'url'}
          className={`fix4b-btn${mode === 'url' ? ' primary' : ''}`}
          disabled={busy}
          onClick={() => {
            setMode('url');
            setErr('');
          }}
        >
          <Link2 size={13} aria-hidden="true" /> 주소로 읽어 오기
        </button>
        <button
          type="button"
          role="tab"
          aria-selected={mode === 'text'}
          className={`fix4b-btn${mode === 'text' ? ' primary' : ''}`}
          disabled={busy}
          onClick={() => {
            setMode('text');
            setErr('');
          }}
        >
          <FileText size={13} aria-hidden="true" /> 글 붙여 넣기
        </button>
        <button
          type="button"
          role="tab"
          aria-selected={mode === 'file'}
          className={`fix4b-btn${mode === 'file' ? ' primary' : ''}`}
          disabled={busy}
          onClick={() => {
            setMode('file');
            setErr('');
          }}
        >
          <FileUp size={13} aria-hidden="true" /> 파일 올리기
        </button>
      </div>

      {err && (
        <div
          role="alert"
          style={{
            padding: '8px 10px',
            border: '1px solid var(--bad)',
            background: 'var(--bad-soft)',
            fontSize: 12,
            fontWeight: 600,
            color: 'var(--ink)',
          }}
        >
          {err}
        </div>
      )}

      {mode === 'url' ? (
        <>
          <div>
            <label htmlFor={`${idPrefix}-urls`} className="user-intel-label">
              회사 소개나 IR 주소 (한 줄에 하나씩, 한 번에 5개까지)
            </label>
            <textarea
              ref={urlsRef}
              id={`${idPrefix}-urls`}
              className="textarea"
              rows={3}
              value={urls}
              disabled={busy || disabled}
              onChange={(e) => setRead({ urls: e.target.value, err: '' })}
              aria-describedby={`${idPrefix}-urls-help`}
              placeholder="https://..."
            />
            <div id={`${idPrefix}-urls-help`} style={{ fontSize: 12, color: 'var(--soft)', marginTop: 4 }}>
              프로그램이 그 페이지를 열어 글과 숫자를 ‘모아 둔 기업 자료’에 넣어요. PDF 주소도 돼요. 내 글은 보내지 않아요.
              {browser === '' && ' 지금은 Chrome이나 Edge를 찾지 못해 PDF 주소만 읽을 수 있어요.'}
            </div>
          </div>
          <HomeConfirm id={`${idPrefix}-home`} urls={urls} homeFor={homeFor} disabled={busy || Boolean(disabled)} onPick={setHomeFor} />
          <div style={{ display: 'flex', gap: 6, flexWrap: 'wrap', alignItems: 'center' }}>
            {fills.map((f) => (
              <button
                key={f.label}
                type="button"
                className="fix4b-btn"
                title={f.url}
                disabled={busy || disabled || urls.split('\n').includes(f.url)}
                onClick={() => setRead({ urls: [urls.trimEnd(), f.url].filter(Boolean).join('\n'), err: '' })}
              >
                <Plus size={13} aria-hidden="true" /> {f.label}
              </button>
            ))}
            <a
              className="fix4b-btn"
              href={`https://www.google.com/search?q=${encodeURIComponent(`${company || ''} IR`.trim())}`}
              target="_blank"
              rel="noreferrer"
              style={{ textDecoration: 'none' }}
            >
              Google에서 IR 찾기 <ExternalLink size={11} aria-hidden="true" />
            </a>
          </div>
        </>
      ) : mode === 'text' ? (
        <>
          <div className="user-intel-grid">
            <div>
              <label htmlFor={`${idPrefix}-title`} className="user-intel-label">
                자료 제목
              </label>
              <input
                id={`${idPrefix}-title`}
                className="input"
                value={title}
                disabled={saving || disabled}
                onChange={(e) => setRead({ title: e.target.value })}
                placeholder="예: 2025년 사업보고서 실적 요약"
              />
            </div>
            <div>
              <label htmlFor={`${idPrefix}-url`} className="user-intel-label">
                출처 주소 (선택)
              </label>
              <input
                id={`${idPrefix}-url`}
                className="input"
                value={url}
                disabled={saving || disabled}
                onChange={(e) => setRead({ url: e.target.value })}
                placeholder="https://..."
              />
            </div>
          </div>

          <div>
            <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: 4 }}>
              <label htmlFor={`${idPrefix}-text`} className="user-intel-label" style={{ marginBottom: 0 }}>
                자료 내용 *
              </label>
              <span style={{ fontSize: 12, color: 'var(--soft)' }}>{text.length.toLocaleString()}자</span>
            </div>
            <textarea
              ref={textRef}
              id={`${idPrefix}-text`}
              className="textarea"
              rows={5}
              value={text}
              disabled={saving || disabled}
              onChange={(e) => setRead({ text: e.target.value })}
              placeholder="매출·영업이익·신사업 투자·공시 내용 등 직접 찾은 기업 자료를 붙여 넣어 주세요."
            />
          </div>
        </>
      ) : (
        <div className="user-intel-grid">
          <div>
            <label htmlFor={`${idPrefix}-file-title`} className="user-intel-label">
              자료 제목 (선택 · 비우면 파일 이름을 써요)
            </label>
            <input
              id={`${idPrefix}-file-title`}
              className="input"
              value={title}
              disabled={saving || disabled}
              onChange={(e) => setRead({ title: e.target.value })}
              placeholder="예: IR 발표 자료"
            />
          </div>
          <div>
            <label htmlFor={`${idPrefix}-file`} className="user-intel-label">
              파일 고르기 (TXT · MD · PDF · DOCX · PPTX)
            </label>
            <input
              ref={fileInputRef}
              id={`${idPrefix}-file`}
              type="file"
              accept=".txt,.md,.pdf,.docx,.pptx"
              disabled={saving || disabled}
              onChange={(e) => {
                setFile(e.target.files?.[0] || null);
                setErr('');
              }}
              style={{ fontSize: 12.5, width: '100%' }}
            />
            <div style={{ fontSize: 12, color: 'var(--soft)', marginTop: 4 }}>
              파일에서 글자를 뽑는 일은 이 컴퓨터 안에서만 해요.
            </div>
          </div>
        </div>
      )}

      <div style={{ display: 'flex', justifyContent: 'flex-end', gap: 8 }}>
        <button
          ref={submitRef}
          type="submit"
          className="fix4b-btn primary"
          // 읽는 동안 꺼 버리면 자판으로 누른 사람의 초점이 사라져요. 누름은 handleSubmit 이 막아요
          aria-disabled={busy}
          aria-busy={busy && !approving}
          disabled={saving || disabled || (mode === 'url' ? !urls.trim() : mode === 'text' ? !text.trim() : !file)}
        >
          {approving && mode === 'url' ? '승인을 기다려요'
            : busy ? <Activity variant="button" label={mode === 'url' && reading ? '읽는 중' : '더하는 중'} />
              : mode === 'url' ? <><Link2 size={13} aria-hidden="true" /> 읽어 오기</>
                : <><Plus size={13} aria-hidden="true" /> 모아 둔 자료에 더하기</>}
        </button>
      </div>

      {mode === 'url' && reading && (
        <div style={{ display: 'flex', justifyContent: 'flex-end', alignItems: 'center', gap: 8, flexWrap: 'wrap', fontSize: 13 }}>
          <span role="status" style={{ display: 'inline-flex', alignItems: 'center', gap: 6 }}>
            {!approving && <Activity variant="icon" label="" />}
            {approving ? '승인 창에서 읽을 주소를 확인해 주세요' : stopping ? '그만두는 중이에요. 열고 있던 페이지가 닫히면 멈춰요' : run?.stage || '읽을 준비를 하고 있어요'}
          </span>
          {run && (
            <button
              type="button"
              className="fix4b-btn"
              disabled={stopping}
              onClick={() => {
                submitRef.current?.focus();
                setCancelling(run.run_id);
                cancelRun(run.run_id).catch(() => {
                  setCancelling('');
                  onNotify('읽기를 그만두지 못했어요. 잠시 뒤 다시 눌러 주세요.', true);
                });
              }}
            >
              그만두기
            </button>
          )}
        </div>
      )}
      {mode === 'url' && !reading && results.length > 0 && (
        <ul ref={resultsRef} tabIndex={-1} className="user-intel-results" aria-label="주소마다 읽은 결과">
          {results.map((r) => (
            <li key={r.url}>
              {r.ok
                ? <Check size={14} aria-hidden="true" style={{ color: 'var(--ok)' }} />
                : <TriangleAlert size={14} aria-hidden="true" style={{ color: 'var(--warn)' }} />}
              <div>
                <strong>{r.ok ? `읽었어요 · ${r.title} (${r.chars.toLocaleString()}자)` : `읽지 못했어요 · ${r.reason}`}</strong>
                <span>{r.url}</span>
              </div>
              {!r.ok && (
                <button type="button" className="fix4b-btn" onClick={() => pasteInstead(r.url)}>
                  <FileText size={13} aria-hidden="true" /> 글로 붙여 넣기
                </button>
              )}
            </li>
          ))}
        </ul>
      )}
    </form>
  );
};
