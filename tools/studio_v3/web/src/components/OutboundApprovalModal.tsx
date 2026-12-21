import React, { useEffect, useRef, useState } from 'react';
import { ChevronDown, ChevronRight, ShieldCheck, X } from 'lucide-react';
import { api } from '../api';
import type { OutboundPreview } from '../types_outbound';
import './OutboundApprovalModal.css';
import { RequestMaterialList } from './RequestMaterialsPreview';

interface Props {
  preview: OutboundPreview | null;
  onApproved: () => void;
  onDeclined: () => void;
}

const FOCUSABLE_SELECTOR =
  'button:not([disabled]), [href], input:not([disabled]), select:not([disabled]), textarea:not([disabled]), [tabindex]:not([tabindex="-1"])';

function summarizeNotSent(lines: string[]): string {
  if (!lines || lines.length === 0) {
    return '남의 합격 글 원문과 다른 지원할 곳의 글은 보내지 않아요.';
  }
  const shortParts = lines.slice(0, 3).map((ln) => ln.replace(/\([^)]*\)/g, '').trim());
  const tail = lines.length > 3 ? ` 외 ${lines.length - 3}가지` : '';
  return `${shortParts.join(' · ')}${tail}`;
}

export const OutboundApprovalModal: React.FC<Props> = ({ preview, onApproved, onDeclined }) => {
  const [current, setCurrent] = useState<OutboundPreview | null>(preview);
  const [submitting, setSubmitting] = useState(false);
  const [showDetails, setShowDetails] = useState(false);
  const [notice, setNotice] = useState<{ text: string; isErr?: boolean } | null>(null);
  const boxRef = useRef<HTMLDivElement>(null);
  const firstBtnRef = useRef<HTMLButtonElement>(null);
  const prevFocusRef = useRef<HTMLElement | null>(null);

  useEffect(() => {
    setCurrent(preview);
    setSubmitting(false);
    setShowDetails(false);
    setNotice(null);
  }, [preview]);

  useEffect(() => {
    if (!current) return;
    prevFocusRef.current = document.activeElement instanceof HTMLElement ? document.activeElement : null;
    const focusTimer = window.setTimeout(() => {
      const target =
        firstBtnRef.current ||
        boxRef.current?.querySelector<HTMLElement>('button:not([disabled])') ||
        null;
      target?.focus();
    }, 10);

    const onKeyDown = (e: KeyboardEvent) => {
      if (e.key === 'Escape') {
        e.preventDefault();
        if (!submitting) onDeclined();
        return;
      }
      if (e.key === 'Tab' && boxRef.current) {
        const nodes = Array.from(boxRef.current.querySelectorAll<HTMLElement>(FOCUSABLE_SELECTOR));
        if (nodes.length === 0) {
          e.preventDefault();
          return;
        }
        const first = nodes[0];
        const last = nodes[nodes.length - 1];
        const active = document.activeElement;
        if (e.shiftKey) {
          if (active === first || !boxRef.current.contains(active)) {
            e.preventDefault();
            last.focus();
          }
        } else if (active === last || !boxRef.current.contains(active)) {
          e.preventDefault();
          first.focus();
        }
      }
    };

    window.addEventListener('keydown', onKeyDown, true);
    return () => {
      window.clearTimeout(focusTimer);
      window.removeEventListener('keydown', onKeyDown, true);
      if (prevFocusRef.current && document.contains(prevFocusRef.current)) {
        prevFocusRef.current.focus();
      }
    };
  }, [current, submitting, onDeclined]);

  if (!current) return null;

  const handleApprove = async () => {
    if (submitting) return;
    setSubmitting(true);
    setNotice(null);
    try {
      const res = await api.approveOutbound(current.approve_payload);
      if (res.changed && res.preview) {
        setCurrent(res.preview);
        setNotice({
          text: res.error || '보낼 곳이나 보내는 범위가 바뀌었어요. 바뀐 내용을 확인한 뒤 다시 승인해 주세요.',
        });
        setSubmitting(false);
        return;
      }
      if (res.approved) {
        onApproved();
        return;
      }
      setNotice({ text: res.error || '승인을 저장하지 못했어요. 잠시 뒤 다시 눌러 주세요.', isErr: true });
      setSubmitting(false);
    } catch (e: any) {
      setNotice({ text: e?.message || '승인을 저장하지 못했어요. 잠시 뒤 다시 눌러 주세요.', isErr: true });
      setSubmitting(false);
    }
  };

  const dest = current.destination;
  const visibleSends = current.sends.filter((item) => !((item as any).hide_when_empty && item.chars === 0));
  const whereParts: string[] = [];
  if (dest.uses_ai !== false) {
    const modelPart = dest.model_label ? ` (${dest.model_label})` : '';
    whereParts.push(`${dest.agent_name}${modelPart}`);
  }
  if (current.external_sites.length > 0) {
    whereParts.push(`바깥 사이트 ${current.external_sites.length}곳`);
  }
  if (current.browser) whereParts.push(current.browser);
  const whereSummary = whereParts.join(' · ') || dest.agent_name;
  const sendLabelSummary = visibleSends
    .slice(0, 3)
    .map((s) => s.label)
    .join(' · ');
  const sendExtraCount = visibleSends.length > 3 ? ` 외 ${visibleSends.length - 3}가지` : '';

  return (
    <div
      className="modal-backdrop"
      role="dialog"
      aria-modal="true"
      aria-labelledby="outbound-approval-title"
      onClick={() => {
        if (!submitting) onDeclined();
      }}
    >
      <div
        ref={boxRef}
        className="outbound-modal-box"
        onClick={(e) => e.stopPropagation()}
      >
        <div className="outbound-modal-head">
          <div className="outbound-modal-title-wrap">
            <h2 id="outbound-approval-title" className="outbound-modal-title">
              <ShieldCheck size={17} style={{ color: 'var(--accent)', flex: 'none' }} aria-hidden="true" />
              <span>바깥으로 보내기 전에 확인해 주세요</span>
            </h2>
            <p className="outbound-modal-sub">{current.title}</p>
          </div>
          <button
            ref={firstBtnRef}
            type="button"
            className="icon-btn outbound-close-btn"
            aria-label="보내지 않고 닫기"
            disabled={submitting}
            onClick={onDeclined}
          >
            <X size={16} />
          </button>
        </div>

        <div className="outbound-modal-body">
          {notice && (
            <div className={`outbound-notice ${notice.isErr ? 'is-err' : ''}`} role="alert">
              {notice.text}
            </div>
          )}

          {/* 세 줄 핵심 요약: 어디로 · 몇 자 · 안 나가는 것 */}
          <dl className="outbound-summary-list" aria-label="전송 핵심 요약">
            <div className="outbound-summary-row">
              <dt>어디로</dt>
              <dd>
                <span className="outbound-summary-strong">{whereSummary}</span>
                {dest.uses_ai !== false && (
                  <span className={`outbound-badge ${dest.installed ? 'is-ok' : 'is-bad'}`}>
                    {dest.installed ? '설치됨' : '설치 확인 필요'}
                  </span>
                )}
              </dd>
            </div>
            <div className="outbound-summary-row">
              <dt>몇 자</dt>
              <dd>
                <span className="outbound-summary-strong">
                  {current.request_total_chars !== undefined ? `이번 요청 약 ${current.request_total_chars.toLocaleString()}자` : `약 ${current.total_chars.toLocaleString()}자`}
                </span>
                {sendLabelSummary && (
                  <span className="outbound-summary-sub">
                    {current.request_items && `이 작업 승인 범위 약 ${current.total_chars.toLocaleString()}자 · `}({sendLabelSummary}{sendExtraCount})
                  </span>
                )}
              </dd>
            </div>
            <div className="outbound-summary-row">
              <dt>안 나가는 것</dt>
              <dd>{summarizeNotSent(current.not_sent)}</dd>
            </div>
          </dl>

          {(current.browser === 'Chrome' || current.browser === 'Edge') && (
            <p className="outbound-once-hint">
              공개 페이지는 {current.browser}의 임시 창에서 읽어요. 내 로그인 정보와 방문 기록은 쓰지 않아요.
              처음 사용하거나 도구를 복구할 때는 PyPI에서 Playwright를 받아요(약 40~51MB).
            </p>
          )}
          {current.research_note && <p className="outbound-once-hint">{current.research_note}</p>}
          <p className="outbound-once-hint">{current.once_note}</p>

          {/* 실행 명령과 자세한 목록은 '자세히' 뒤에 배치 */}
          <div className="outbound-details-wrap">
            <button
              type="button"
              className="outbound-details-toggle"
              aria-expanded={showDetails}
              aria-controls="outbound-details-panel"
              onClick={() => setShowDetails((v) => !v)}
            >
              {showDetails ? <ChevronDown size={15} aria-hidden="true" /> : <ChevronRight size={15} aria-hidden="true" />}
              <span>{showDetails ? '자세히 접기' : '자세히 보기 (실행 명령 · 항목별 글자 수 · 안 나가는 것 전체)'}</span>
            </button>

            {showDetails && (
              <div id="outbound-details-panel" className="outbound-details-panel">
                {current.request_items && <section className="outbound-sec" aria-label="이번에 보내는 것">
                  <div className="outbound-sec-head">
                    <h3 className="outbound-sec-h">이번에 보내는 것</h3>
                    <span className="outbound-sec-meta">약 {current.request_total_chars?.toLocaleString()}자</span>
                  </div>
                  <RequestMaterialList items={current.request_items} />
                </section>}
                {/* 1. 보낼 곳 & 실행 명령 */}
                <section className="outbound-sec" aria-label="보낼 곳과 실행 명령">
                  <div className="outbound-sec-head">
                    <h3 className="outbound-sec-h">보낼 곳과 실행 명령</h3>
                  </div>
                  <div className="outbound-dest-card">
                    <div className="outbound-dest-row">
                      <div>
                        <span className="outbound-dest-name">{dest.agent_name}</span>
                        {dest.how && <span className="outbound-dest-how">· {dest.how}</span>}
                      </div>
                      <span className={`outbound-badge ${dest.installed ? 'is-ok' : 'is-bad'}`}>
                        {dest.installed ? '이 컴퓨터에 설치됨' : '설치 확인 필요'}
                      </span>
                    </div>
                    {(dest.model_label || dest.effort_label) && (
                      <dl className="outbound-dest-meta">
                        <div className="outbound-dest-meta-row">
                          <dt>모델</dt>
                          <dd>{dest.model_label || '기본 (프로그램이 정한 모델)'}</dd>
                        </div>
                        <div className="outbound-dest-meta-row">
                          <dt>생각하는 세기</dt>
                          <dd>{dest.effort_label || '기본'}</dd>
                        </div>
                      </dl>
                    )}
                    <p className="outbound-cmd-label">
                      이 컴퓨터에서 실행할 명령이에요. 다르게 보이면 승인하지 마세요.
                    </p>
                    <pre className="outbound-cmd" tabIndex={0} aria-label="실행할 명령">
                      {dest.command}
                    </pre>
                  </div>
                </section>

                {/* 2. 보내는 것 상세 */}
                <section className="outbound-sec" aria-label="보내는 것">
                  <div className="outbound-sec-head">
                    <h3 className="outbound-sec-h">이 작업에서 승인하는 범위</h3>
                    <span className="outbound-sec-meta">
                      지금 기준 합계 {current.total_chars.toLocaleString()}자
                    </span>
                  </div>
                  <ul className="outbound-send-list">
                    {visibleSends.map((item) => (
                      <li key={item.id} className="outbound-send-item">
                        <div className="outbound-send-main">
                          <span className="outbound-send-label">{item.label}</span>
                          {item.detail && <span className="outbound-send-detail">{item.detail}</span>}
                        </div>
                        <div className="outbound-send-nums">
                          {item.count.toLocaleString()}
                          {item.unit} · {item.chars.toLocaleString()}자
                        </div>
                      </li>
                    ))}
                  </ul>
                </section>

                {/* 3. 보내지 않는 것 전체 */}
                <section className="outbound-sec" aria-label="보내지 않는 것">
                  <h3 className="outbound-sec-h">보내지 않는 것</h3>
                  <ul className="outbound-plain-list">
                    {current.not_sent.map((line, i) => (
                      <li key={i}>{line}</li>
                    ))}
                  </ul>
                </section>

                {/* 4. 뒤에서 더 부르는 횟수 */}
                <section className="outbound-sec" aria-label="뒤에서 더 부르는 횟수">
                  <h3 className="outbound-sec-h">뒤에서 더 부르는 횟수</h3>
                  <div className="outbound-note-box">
                    <strong>{current.extra_calls.summary}</strong>
                    {current.extra_calls.details.length > 0 && (
                      <ul className="outbound-plain-list">
                        {current.extra_calls.details.map((d, i) => (
                          <li key={i}>{d}</li>
                        ))}
                      </ul>
                    )}
                  </div>
                </section>

                {/* 5. 묻는 바깥 사이트 */}
                {current.external_sites.length > 0 && (
                  <section className="outbound-sec" aria-label="묻는 바깥 사이트">
                    <h3 className="outbound-sec-h">
                      묻는 바깥 사이트 ({current.external_sites.length}곳)
                    </h3>
                    <ul className="outbound-site-list">
                      {current.external_sites.map((site, i) => (
                        <li key={i} className="outbound-site-item">
                          <div className="outbound-site-head">
                            <span className="outbound-site-name">{site.name}</span>
                            <span className="outbound-site-host">{site.host}</span>
                          </div>
                          <span className="outbound-site-what">{site.what_sent}</span>
                        </li>
                      ))}
                    </ul>
                  </section>
                )}

                {/* 6. 할 수 있는 일 */}
                <div className="outbound-note-box">
                  <span>{current.can}</span>
                </div>
              </div>
            )}
          </div>
        </div>

        <div className="outbound-modal-foot">
          <button
            type="button"
            className="btn outbound-btn"
            disabled={submitting}
            onClick={onDeclined}
          >
            보내지 않기
          </button>
          <button
            type="button"
            className="btn accent outbound-btn"
            disabled={submitting}
            onClick={handleApprove}
          >
            {submitting ? '승인하는 중…' : '승인하고 보내기'}
          </button>
        </div>
      </div>
    </div>
  );
};
