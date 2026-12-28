import React, { useEffect, useMemo, useRef, useState } from 'react';
import { AlertTriangle, Check, RefreshCw, X } from 'lucide-react';
import { api, ConflictError } from '../api';
import {
  checkTargetIntel,
  disclosureAckKey,
  type IntelCheckReport,
  type IntelEditSection,
} from '../api_intel_check';
import type { SourceItem, TargetItem } from '../types';
import { formatSaveError, registerSaveGuard } from '../utils/saveGuard';
import { Activity } from './motion/Activity';
import { IntelCheckBadge } from './IntelCheckBadge';
import { TargetIntelProposalEditor, tidyIntel } from './TargetIntelProposalEditor';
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

const sameIntel = (a: unknown, b: unknown) =>
  JSON.stringify(tidyIntel((a ?? {}) as Record<string, any>)) === JSON.stringify(tidyIntel((b ?? {}) as Record<string, any>));

const sameText = (a: unknown, b: unknown) => sameIntel({ ...(a ?? {}), user_checked: undefined }, { ...(b ?? {}), user_checked: undefined });

const checkedOf = (intel?: Record<string, any> | null): { numbers: string[]; disclosures: string[] } => {
  const list = (v: unknown) => (Array.isArray(v) ? v.map((x) => String(x)) : []);
  return { numbers: list(intel?.user_checked?.numbers), disclosures: list(intel?.user_checked?.disclosures) };
};

/** 지금 저장된 확인 표시(theirs)에 이 창에서 더한 것만 더한다. 표시는 더하거나 모두 되돌릴 수만 있어, 있던 것이 빠졌으면 되돌린 것이다. */
function mergeChecked(was: Record<string, any>, mine: Record<string, any>, theirs: Record<string, any>) {
  const [old, now, kept] = [checkedOf(was), checkedOf(mine), checkedOf(theirs)];
  if ((['numbers', 'disclosures'] as const).some((k) => old[k].some((x) => !now[k].includes(x)))) return mine.user_checked;
  const add = (k: 'numbers' | 'disclosures') => Array.from(new Set([...kept[k], ...now[k].filter((x) => !old[k].includes(x))]));
  return { numbers: add('numbers'), disclosures: add('disclosures') };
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
  const savingRef = useRef<Promise<void> | null>(null); // 답을 기다리는 저장. 떠나기와 Esc 가 이것을 본다

  const [editing, setEditing] = useState(false);
  const [draft, setDraft] = useState<Record<string, any> | null>(null);
  const [base, setBase] = useState<TargetItem | null>(null); // 고치기 시작한 때의 지원할 곳. 그 뒤에 바뀐 것을 모르고 덮지 않게 한다
  const draftRef = useRef(draft);
  draftRef.current = draft;
  const [liveReport, setLiveReport] = useState<IntelCheckReport | null>(null);
  const [focusSection, setFocusSection] = useState<IntelEditSection | null>(null);
  const [focusIndex, setFocusIndex] = useState<number | null>(null);

  const intelKey = useMemo(
    () => (target.intel ? `${target.id}:${target.updated_at}:${JSON.stringify(target.intel)}` : ''),
    [target.id, target.updated_at, target.intel]
  );

  const intelJson = useMemo(() => JSON.stringify(target.intel ?? {}), [target.intel]);
  const isModifiedRef = useRef(false);
  isModifiedRef.current = editing && draft !== null && !sameIntel(draft, base?.intel);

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

  const closeEditor = () => {
    setEditing(false);
    setDraft(null);
    setBase(null);
    setLiveReport(null);
    setFocusSection(null);
    setFocusIndex(null);
    draftRef.current = null;
    isModifiedRef.current = false;
  };

  // 아직 고치지 않은 채 열어 둔 칸은 새 분석으로 바꾸고, 고친 것이 있으면 그대로 둔다
  useEffect(() => {
    if (!editing || isModifiedRef.current) return;
    if (!target.intel) {
      closeEditor();
      return;
    }
    setBase(target);
    setDraft(deepClone(target.intel as Record<string, any>));
  }, [intelJson]);

  useEffect(() => {
    if (!target.intel || running) {
      setReport(null);
      // 도는 동안 빠졌던 고치는 칸이 다시 붙을 때, 앞서 부탁한 자리로 초점을 또 옮기지 않는다(다른 데에 치는 글이 들어간다)
      setFocusSection(null);
      setFocusIndex(null);
      return;
    }
    void loadCheck();
  }, [intelKey, running]);

  // 편집 중 실시간 맞춰 보기
  useEffect(() => {
    if (!editing || !draft) return;
    let alive = true;
    const timer = window.setTimeout(() => {
      checkTargetIntel(target.id, tidyIntel(draft))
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
      // 저장을 누른 뒤에 떠나면 그 저장이 끝나기를 기다린다. 누르지 않은 글은 대신 저장하지 않고 묻는다
      flushNow: async () => {
        await savingRef.current;
        return !isModifiedRef.current;
      },
    });
  }, [target.id]);

  // Esc 로 편집 취소
  useEffect(() => {
    if (!editing || running) return;
    const onKey = (e: KeyboardEvent) => {
      if (e.key === 'Escape') {
        e.preventDefault();
        cancelEdit();
      }
    };
    window.addEventListener('keydown', onKey);
    return () => window.removeEventListener('keydown', onKey);
  }, [editing, running]);

  if (!target.intel || running) return null;

  const openEditor = (section: IntelEditSection, itemIndex?: number | null) => {
    if (!target.intel) return;
    if (!editing) {
      setBase(target);
      setDraft(deepClone(target.intel as Record<string, any>));
      setLiveReport(report);
    }
    setFocusSection(section);
    setFocusIndex(itemIndex ?? null);
    setEditing(true);
  };

  const cancelEdit = () => {
    if (savingRef.current) return;
    if (isModifiedRef.current) {
      if (!window.confirm('고치고 있는 기업 분석 내용이 있어요. 고친 내용을 버리고 닫을까요?')) return;
    }
    closeEditor();
  };

  const runSave = (save: () => Promise<boolean>, successMsg: string) => {
    if (savingRef.current) return;
    setSaving(true);
    savingRef.current = (async () => {
      try {
        if (!(await save())) return;
        await onReload();
        onNotify(successMsg);
      } catch (e: any) {
        onNotify(formatSaveError(e, '기업 분석을 저장하지 못했어요.'), true);
      } finally {
        savingRef.current = null;
        setSaving(false);
      }
    })();
  };

  const saveDraft = (edited: Record<string, any>) =>
    runSave(async () => {
      const nextIntel = tidyIntel(edited);
      const was = (base ?? target).intel as Record<string, any>;
      let saved: TargetItem;
      try {
        saved = await api.updateTarget(base ?? target, { intel: nextIntel });
      } catch (e) {
        if (!(e instanceof ConflictError) || !e.current?.updated_at) throw e;
        const latest = e.current as TargetItem;
        const theirs = latest.intel as Record<string, any> | null | undefined;
        // 글은 한쪽만 고쳤으면 묻지 않고 그 글을 남긴다. 확인 표시는 두 창의 것을 합친다
        const text = !theirs ? null : sameText(was, nextIntel) ? theirs : sameText(was, theirs) ? nextIntel : null;
        if (theirs && text) {
          saved = await api.updateTarget(latest, { intel: { ...text, user_checked: mergeChecked(was, nextIntel, theirs) } as TargetItem['intel'] });
        } else {
          if (!window.confirm('고치는 사이에 기업 분석이 바뀌었어요. 지금 고친 내용으로 바꿔 저장할까요? 취소하면 고친 내용은 그대로 열려 있어요.')) {
            await onReload(); // 고친 내용을 버리고 다시 열면 다른 창의 분석에서 시작하게
            return false;
          }
          saved = await api.updateTarget(latest, { intel: nextIntel });
        }
      }
      // 저장하는 사이에 더 친 글이 있으면 닫지 않고 이어서 고친다. 다른 창의 글이 남았으면 바탕을 그대로 두어 다음에 저장할 때 묻는다
      if (!draftRef.current || sameIntel(draftRef.current, nextIntel)) closeEditor();
      else if (sameText(saved.intel, nextIntel)) {
        setBase(saved);
        setDraft((d) => d && { ...d, user_checked: (saved.intel as Record<string, any>).user_checked });
      }
      return true;
    }, '고친 기업 분석을 저장했어요.');

  /** 확인 표시를 바꾼다. 고치는 중이면 고치던 글에 함께 넣어 두었다가 같이 저장한다. */
  const saveChecked = (change: (intel: Record<string, any>) => void, successMsg: string) => {
    if (!target.intel || saving) return;
    if (editing && draft) {
      const next = deepClone(draft);
      change(next);
      setDraft(next);
      onNotify(`${successMsg} '고친 내용 저장'을 누르면 함께 저장돼요.`);
      return;
    }
    // 이 창이 아는 분석을 통째로 보내면 다른 창이 고친 글을 되돌린다. 지금 저장된 분석에 표시만 한다
    runSave(async () => {
      await api.changeTarget(target, (now) => {
        if (!now.intel) throw new Error('그사이 기업 분석이 없어졌어요. 화면을 새로 고쳐 확인해 주세요.');
        const next = deepClone(now.intel as Record<string, any>);
        change(next);
        return { intel: next };
      });
      return true;
    }, successMsg);
  };

  const handleConfirmNumber = (shown: string) =>
    saveChecked((intel) => {
      const uc = checkedOf(intel);
      intel.user_checked = { ...uc, numbers: Array.from(new Set([...uc.numbers, shown])) };
    }, `'${shown}' 숫자를 확인 완료로 남겼어요.`);

  const handleConfirmDisclosure = (title: string, date?: string) =>
    saveChecked((intel) => {
      const uc = checkedOf(intel);
      intel.user_checked = { ...uc, disclosures: Array.from(new Set([...uc.disclosures, disclosureAckKey(title, date)])) };
    }, '공시 항목을 확인 완료로 남겼어요.');

  const handleResetAcknowledged = () => {
    if (saving || !window.confirm('직접 확인 완료로 표시한 항목을 모두 되돌려 다시 볼까요?')) return;
    saveChecked((intel) => { delete intel.user_checked; }, '확인 표시를 되돌렸어요.');
  };

  if (loading && !report) {
    return (
      <div className="num-check-box ok" role="status" aria-live="polite">
        <div className="num-check-bar">
          <span className="num-check-summary">
            <Activity variant="icon" label="" />
            <span>받은 기업 분석의 숫자와 공시를 모아 둔 자료와 맞춰 보고 있어요</span>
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
        marking={saving && !editing}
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
                aria-busy={saving}
                onClick={() => saveDraft(draft)}
              >
                {saving ? <Activity variant="button" label="저장 중" /> : <><Check size={12} aria-hidden="true" /> 고친 내용 저장</>}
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
                aria-busy={saving}
                onClick={() => saveDraft(draft)}
              >
                {saving ? <Activity variant="button" label="저장 중" /> : <><Check size={12} aria-hidden="true" /> 고친 내용 저장</>}
              </button>
            </div>
          </div>
        </section>
      )}
    </div>
  );
};
