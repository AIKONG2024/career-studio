import React, { useEffect, useMemo, useRef, useState } from 'react';
import { AlertTriangle, Check, RefreshCw, X } from 'lucide-react';
import { api } from '../api';
import {
  checkTargetIntel,
  disclosureAckKey,
  type IntelCheckReport,
  type IntelEditSection,
} from '../api_intel_check';
import type { SourceItem, TargetItem } from '../types';
import { formatSaveError, registerSaveGuard } from '../utils/saveGuard';
import { IntelCheckBadge } from './IntelCheckBadge';
import { TargetIntelProposalEditor } from './TargetIntelProposalEditor';
import './NumberCheckExtra.css';

interface Props {
  target: TargetItem;
  sources: SourceItem[];
  running: boolean;
  onReload: () => Promise<void>;
  onNotify: (msg: string, isErr?: boolean) => void;
}

function deepClone<T>(obj: T): T {
  return JSON.parse(JSON.stringify(obj ?? {}));
}

export const TargetIntelCheckBanner: React.FC<Props> = ({
  target,
  sources,
  running,
  onReload,
  onNotify,
}) => {
  const [report, setReport] = useState<IntelCheckReport | null>(null);
  const [loading, setLoading] = useState(false);
  const [err, setErr] = useState('');
  const [saving, setSaving] = useState(false);

  const [editing, setEditing] = useState(false);
  const [draft, setDraft] = useState<Record<string, any> | null>(null);
  const [liveReport, setLiveReport] = useState<IntelCheckReport | null>(null);
  const [focusSection, setFocusSection] = useState<IntelEditSection | null>(null);
  const [focusIndex, setFocusIndex] = useState<number | null>(null);

  const intelKey = useMemo(
    () => (target.intel ? `${target.id}:${target.updated_at}:${JSON.stringify(target.intel)}` : ''),
    [target.id, target.updated_at, target.intel]
  );

  const originalJson = useMemo(() => JSON.stringify(target.intel ?? {}), [target.intel]);
  const isModifiedRef = useRef(false);
  isModifiedRef.current = editing && draft !== null && JSON.stringify(draft) !== originalJson;

  const loadCheck = async () => {
    if (!target.intel) {
      setReport(null);
      setErr('');
      return;
    }
    setLoading(true);
    setErr('');
    try {
      const rep = await checkTargetIntel(target.id, target.intel as Record<string, any>);
      setReport(rep);
    } catch (e: any) {
      setErr(e?.message || '기업 분석의 숫자를 맞춰 보지 못했어요.');
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    setEditing(false);
    setDraft(null);
    setLiveReport(null);
    setFocusSection(null);
    setFocusIndex(null);
    if (!target.intel || running) {
      setReport(null);
      return;
    }
    void loadCheck();
  }, [intelKey, running]);

  // 편집 중 실시간 맞춰 보기
  useEffect(() => {
    if (!editing || !draft) return;
    let alive = true;
    const timer = window.setTimeout(() => {
      checkTargetIntel(target.id, draft)
        .then((rep) => {
          if (alive) setLiveReport(rep);
        })
        .catch(() => {});
    }, 350);
    return () => {
      alive = false;
      window.clearTimeout(timer);
    };
  }, [editing, draft, target.id]);

  // 편집 중 이탈 방지
  useEffect(() => {
    return registerSaveGuard(`intel-check-edit:${target.id}`, {
      isDirty: () => isModifiedRef.current,
    });
  }, [target.id]);

  // Esc 로 편집 취소
  useEffect(() => {
    if (!editing) return;
    const onKey = (e: KeyboardEvent) => {
      if (e.key === 'Escape') {
        e.preventDefault();
        cancelEdit();
      }
    };
    window.addEventListener('keydown', onKey);
    return () => window.removeEventListener('keydown', onKey);
  }, [editing, originalJson]);

  if (!target.intel || running) return null;

  const openEditor = (section: IntelEditSection, itemIndex?: number | null) => {
    if (!target.intel) return;
    setDraft(deepClone(target.intel as Record<string, any>));
    setLiveReport(report);
    setFocusSection(section);
    setFocusIndex(itemIndex ?? null);
    setEditing(true);
  };

  const cancelEdit = () => {
    if (isModifiedRef.current) {
      if (!window.confirm('고치고 있는 기업 분석 내용이 있어요. 고친 내용을 버리고 닫을까요?')) return;
    }
    setEditing(false);
    setDraft(null);
    setLiveReport(null);
    setFocusSection(null);
    setFocusIndex(null);
  };

  const saveIntelPatch = async (nextIntel: Record<string, any>, successMsg: string) => {
    setSaving(true);
    try {
      await api.updateTarget(target, { intel: nextIntel });
      setEditing(false);
      setDraft(null);
      setLiveReport(null);
      await onReload();
      const fresh = await checkTargetIntel(target.id, nextIntel);
      setReport(fresh);
      onNotify(successMsg);
    } catch (e: any) {
      onNotify(formatSaveError(e, '기업 분석을 저장하지 못했어요.'), true);
    } finally {
      setSaving(false);
    }
  };

  const handleConfirmNumber = async (shown: string) => {
    if (!target.intel || saving) return;
    const next = deepClone(target.intel as Record<string, any>);
    const uc = next.user_checked && typeof next.user_checked === 'object' ? { ...next.user_checked } : {};
    const prevNums: string[] = Array.isArray(uc.numbers) ? uc.numbers.map((x: any) => String(x)) : [];
    const nextNums = Array.from(new Set([...prevNums, shown]));
    next.user_checked = {
      numbers: nextNums,
      disclosures: Array.isArray(uc.disclosures) ? uc.disclosures : [],
    };
    await saveIntelPatch(next, `'${shown}' 숫자를 확인 완료로 남겼어요.`);
  };

  const handleConfirmDisclosure = async (title: string, date?: string) => {
    if (!target.intel || saving) return;
    const key = disclosureAckKey(title, date);
    const next = deepClone(target.intel as Record<string, any>);
    const uc = next.user_checked && typeof next.user_checked === 'object' ? { ...next.user_checked } : {};
    const prevDiscs: string[] = Array.isArray(uc.disclosures) ? uc.disclosures.map((x: any) => String(x)) : [];
    const nextDiscs = Array.from(new Set([...prevDiscs, key]));
    next.user_checked = {
      numbers: Array.isArray(uc.numbers) ? uc.numbers : [],
      disclosures: nextDiscs,
    };
    await saveIntelPatch(next, '공시 항목을 확인 완료로 남겼어요.');
  };

  const handleResetAcknowledged = async () => {
    if (!target.intel || saving) return;
    if (!window.confirm('직접 확인 완료로 표시한 항목을 모두 되돌려 다시 볼까요?')) return;
    const next = deepClone(target.intel as Record<string, any>);
    delete next.user_checked;
    await saveIntelPatch(next, '확인 표시를 되돌렸어요.');
  };

  if (loading && !report) {
    return (
      <div className="num-check-box ok" role="status" aria-live="polite">
        <div className="num-check-bar">
          <span className="num-check-summary">
            <RefreshCw size={13} className="spin" aria-hidden="true" />
            <span>받은 기업 분석의 숫자와 공시를 모아 둔 자료와 맞춰 보고 있어요…</span>
          </span>
        </div>
      </div>
    );
  }

  if (err && !report) {
    return (
      <div className="num-check-box" role="alert">
        <div className="num-check-bar">
          <span className="num-check-summary">
            <AlertTriangle size={14} aria-hidden="true" />
            <span>{err}</span>
          </span>
          <button type="button" className="intel-action-btn" onClick={() => void loadCheck()}>
            <RefreshCw size={12} aria-hidden="true" /> 다시 맞춰 보기
          </button>
        </div>
      </div>
    );
  }

  const shownReport = editing ? (liveReport || report) : report;
  if (!shownReport) return null;

  return (
    <div style={{ display: 'flex', flexDirection: 'column', gap: 10 }}>
      <IntelCheckBadge
        report={shownReport}
        mode="dashboard"
        busy={saving}
        onEditSection={openEditor}
        onConfirmNumber={handleConfirmNumber}
        onConfirmDisclosure={handleConfirmDisclosure}
        onResetAcknowledged={handleResetAcknowledged}
      />

      {editing && draft && (
        <section className="intel-dash-edit-panel" aria-label="받은 기업 분석 고치기">
          <div className="intel-editor-sec-head">
            <strong style={{ fontSize: 13.5 }}>받은 기업 분석 내용 고치기</strong>
            <div className="intel-ctx-actions">
              <button type="button" className="intel-action-btn" disabled={saving} onClick={cancelEdit}>
                <X size={12} aria-hidden="true" /> 취소
              </button>
              <button
                type="button"
                className="intel-action-btn primary"
                disabled={saving}
                onClick={() => void saveIntelPatch(draft, '고친 기업 분석을 저장했어요.')}
              >
                <Check size={12} aria-hidden="true" /> {saving ? '저장 중…' : '고친 내용 저장'}
              </button>
            </div>
          </div>

          <TargetIntelProposalEditor
            idPrefix={`dash-intel-${target.id}`}
            draft={draft}
            onChange={setDraft}
            sources={sources}
            report={liveReport || report}
            focusSection={focusSection}
            focusIndex={focusIndex}
            mode="dashboard"
          />

          <div className="intel-editor-sec-head">
            <span className="num-check-hint">숫자를 고치거나 지우면 위 표시가 바로 다시 계산돼요. Esc 키로 닫을 수 있어요.</span>
            <div className="intel-ctx-actions">
              <button type="button" className="intel-action-btn" disabled={saving} onClick={cancelEdit}>
                취소
              </button>
              <button
                type="button"
                className="intel-action-btn primary"
                disabled={saving}
                onClick={() => void saveIntelPatch(draft, '고친 기업 분석을 저장했어요.')}
              >
                <Check size={12} aria-hidden="true" /> {saving ? '저장 중…' : '고친 내용 저장'}
              </button>
            </div>
          </div>
        </section>
      )}
    </div>
  );
};
