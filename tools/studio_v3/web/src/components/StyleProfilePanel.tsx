import React, { useState } from 'react';
import { Check, Pencil, RotateCcw, Sparkles, Trash2, X } from 'lucide-react';
import { api } from '../api';
import {
  rlhfExtraApi,
  type ExtendedRlhfProfile,
  type StyleProfileMemo,
  type StyleProfileRule,
} from '../api_rlhf';
import { formatSaveError } from '../utils/saveGuard';

interface Props {
  profile: ExtendedRlhfProfile;
  onProfileUpdated: (next: ExtendedRlhfProfile) => void;
  onMemoSynced?: (itemKey: string, note: string) => void;
  onClose: () => void;
  onNotify: (msg: string, isErr?: boolean) => void;
}

export const StyleProfilePanel: React.FC<Props> = ({
  profile,
  onProfileUpdated,
  onMemoSynced,
  onClose,
  onNotify,
}) => {
  const [busy, setBusy] = useState(false);
  const [editingRuleId, setEditingRuleId] = useState<string | null>(null);
  const [ruleDraft, setRuleDraft] = useState('');
  const [editingMemoKey, setEditingMemoKey] = useState<string | null>(null);
  const [memoDraft, setMemoDraft] = useState('');

  const rules: StyleProfileRule[] = profile.rules || [];
  const memos: StyleProfileMemo[] = profile.memos || [];
  const prefs = profile.prefs || { disabled_rules: [], custom_rule_texts: {}, disabled_memos: [] };
  const minLikes = profile.corpus.min_likes_needed ?? 3;
  const likedCount = profile.corpus.liked_count;

  const toggleRule = async (rule: StyleProfileRule) => {
    setBusy(true);
    try {
      const cur = new Set(prefs.disabled_rules || []);
      if (rule.enabled) cur.add(rule.id);
      else cur.delete(rule.id);
      const next = await rlhfExtraApi.saveProfilePrefs({ disabled_rules: Array.from(cur) });
      onProfileUpdated(next);
      onNotify(rule.enabled ? `'${rule.label}' 규칙을 껐어요.` : `'${rule.label}' 규칙을 켰어요.`);
    } catch (e: any) {
      onNotify(formatSaveError(e, '규칙 상태를 바꾸지 못했어요.'), true);
    } finally {
      setBusy(false);
    }
  };

  const saveRuleText = async (ruleId: string, nextText: string) => {
    setBusy(true);
    try {
      const next = await rlhfExtraApi.saveProfilePrefs({
        custom_rule_texts: { [ruleId]: nextText.trim() },
      });
      onProfileUpdated(next);
      setEditingRuleId(null);
      setRuleDraft('');
      onNotify(nextText.trim() ? '규칙 문구를 고쳤어요.' : '원래 규칙 문구로 되돌렸어요.');
    } catch (e: any) {
      onNotify(formatSaveError(e, '규칙 문구를 저장하지 못했어요.'), true);
    } finally {
      setBusy(false);
    }
  };

  const toggleMemo = async (memo: StyleProfileMemo) => {
    setBusy(true);
    try {
      const cur = new Set(prefs.disabled_memos || []);
      if (memo.enabled) cur.add(memo.item_key);
      else cur.delete(memo.item_key);
      const next = await rlhfExtraApi.saveProfilePrefs({ disabled_memos: Array.from(cur) });
      onProfileUpdated(next);
      onNotify(memo.enabled ? '이 메모를 반영에서 뺐어요.' : '이 메모를 다시 반영해요.');
    } catch (e: any) {
      onNotify(formatSaveError(e, '메모 상태를 바꾸지 못했어요.'), true);
    } finally {
      setBusy(false);
    }
  };

  const saveMemoEdit = async (itemKey: string, nextNote: string) => {
    setBusy(true);
    try {
      const saved = await rlhfExtraApi.updateCorpusMemo(itemKey, nextNote.trim());
      const nextProf = await rlhfExtraApi.getProfile();
      onProfileUpdated(nextProf);
      onMemoSynced?.(itemKey, saved.note);
      setEditingMemoKey(null);
      setMemoDraft('');
      onNotify(saved.note ? '메모를 고쳤어요.' : '메모를 지웠어요.');
    } catch (e: any) {
      onNotify(formatSaveError(e, '메모를 저장하지 못했어요.'), true);
    } finally {
      setBusy(false);
    }
  };

  const hasAnyContent =
    profile.active ||
    rules.length > 0 ||
    memos.length > 0 ||
    likedCount > 0 ||
    profile.corpus.disliked_count > 0 ||
    profile.draft.total_count > 0;

  return (
    <div className="panel style-profile-panel" role="region" aria-label="내 문체 기준">
      <div className="panel-title">
        <span style={{ display: 'inline-flex', alignItems: 'center', gap: 6 }}>
          <Sparkles size={15} style={{ color: 'var(--accent)' }} aria-hidden="true" />
          내 문체 기준 (자소서 초안에 자동 반영)
        </span>
        <button type="button" className="style-icon-sm" onClick={onClose} aria-label="내 문체 기준 닫기">
          <X size={14} aria-hidden="true" />
        </button>
      </div>

      {!hasAnyContent ? (
        <div style={{ fontSize: 13, color: 'var(--soft)', lineHeight: 1.6 }}>
          아직 고른 문체 기준이 없어요. 마음에 드는 합격 글에서 <strong>이 문체 닮고 싶다</strong>를 3편 이상 누르거나 좋은 문장에 표시를 남기면 여기에 기준이 정리돼요.
        </div>
      ) : (
        <div style={{ display: 'flex', flexDirection: 'column', gap: 12 }}>
          <div className="style-profile-kpis">
            <div className="sub-card">
              <span className="style-kpi-label">고른 합격 글</span>
              <strong className="style-kpi-val">
                닮고 싶음 {likedCount} · 제외 {profile.corpus.disliked_count}
              </strong>
            </div>
            <div className="sub-card">
              <span className="style-kpi-label">문장 표시</span>
              <strong className="style-kpi-val">
                좋음 {profile.corpus.highlight_good_count} · 어색 {profile.corpus.highlight_bad_count}
              </strong>
            </div>
            <div className="sub-card">
              <span className="style-kpi-label">선호 문단 호흡</span>
              <strong className="style-kpi-val">
                {likedCount >= minLikes && profile.corpus.para_med ? `${profile.corpus.para_med}문단` : '수집 중'}
              </strong>
            </div>
            <div className="sub-card">
              <span className="style-kpi-label">내 초안 피드백</span>
              <strong className="style-kpi-val">{profile.draft.total_count}건</strong>
            </div>
          </div>

          {likedCount < minLikes && (
            <div className="style-sample-hint">
              지금 <strong>{likedCount}편</strong> 골랐어요. 한두 편만으로 치우치지 않도록{' '}
              <strong>{minLikes}편 이상</strong> 고르면 소제목·문단·도입 같은 통계 규칙이 잡혀요.
            </div>
          )}

          {/* 자동 생성 규칙: 켜기/끄기 + 문구 고치기 (L-073) */}
          {rules.length > 0 && (
            <div className="style-rule-list">
              <div style={{ fontSize: 12.5, fontWeight: 700, color: 'var(--ink)' }}>
                자동 정리된 문체 규칙 ({rules.filter((r) => r.enabled).length} / {rules.length}개 켜짐)
              </div>
              {rules.map((rule) => {
                const isEditing = editingRuleId === rule.id;
                return (
                  <div key={rule.id} className={`style-rule-card ${rule.enabled ? '' : 'is-off'}`}>
                    <div className="style-rule-top">
                      <div className="style-rule-meta">
                        <strong>{rule.label}</strong>
                        <span>· {rule.basis}</span>
                        {rule.customized && <span className="style-pill is-accent">직접 고침</span>}
                      </div>
                      <div className="style-rule-actions">
                        <button
                          type="button"
                          role="switch"
                          aria-checked={rule.enabled}
                          disabled={busy}
                          className={`style-switch-btn ${rule.enabled ? 'is-on' : ''}`}
                          onClick={() => void toggleRule(rule)}
                        >
                          {rule.enabled ? '켜짐' : '꺼짐'}
                        </button>
                        {!isEditing && (
                          <button
                            type="button"
                            disabled={busy}
                            className="btn style-btn-sm"
                            onClick={() => {
                              setEditingRuleId(rule.id);
                              setRuleDraft(rule.text);
                            }}
                          >
                            <Pencil size={12} aria-hidden="true" /> 고치기
                          </button>
                        )}
                        {rule.customized && !isEditing && (
                          <button
                            type="button"
                            disabled={busy}
                            className="btn ghost style-btn-sm"
                            onClick={() => void saveRuleText(rule.id, '')}
                          >
                            <RotateCcw size={12} aria-hidden="true" /> 원래대로
                          </button>
                        )}
                      </div>
                    </div>

                    {isEditing ? (
                      <div className="style-inline-edit-row">
                        <label htmlFor={`rule-edit-${rule.id}`} className="style-filter-label" style={{ position: 'absolute', width: 1, height: 1, overflow: 'hidden' }}>
                          {rule.label} 규칙 문구 수정
                        </label>
                        <input
                          id={`rule-edit-${rule.id}`}
                          className="input"
                          value={ruleDraft}
                          maxLength={200}
                          onChange={(e) => setRuleDraft(e.target.value)}
                          onKeyDown={(e) => {
                            if (e.nativeEvent.isComposing) return;
                            if (e.key === 'Enter') {
                              e.preventDefault();
                              void saveRuleText(rule.id, ruleDraft);
                            } else if (e.key === 'Escape') {
                              setEditingRuleId(null);
                            }
                          }}
                        />
                        <button
                          type="button"
                          disabled={busy}
                          className="btn solid style-btn-sm"
                          onClick={() => void saveRuleText(rule.id, ruleDraft)}
                        >
                          <Check size={12} aria-hidden="true" /> 저장
                        </button>
                        <button
                          type="button"
                          className="btn style-btn-sm"
                          onClick={() => setEditingRuleId(null)}
                        >
                          취소
                        </button>
                      </div>
                    ) : (
                      <div className="style-rule-text">{rule.text}</div>
                    )}
                  </div>
                );
              })}
            </div>
          )}

          {/* 내가 적은 메모: 켜기/끄기 + 수정/삭제 (L-073) */}
          {memos.length > 0 && (
            <div className="style-rule-list">
              <div style={{ fontSize: 12.5, fontWeight: 700, color: 'var(--ink)' }}>
                내가 적은 문체 메모 ({memos.filter((m) => m.enabled).length} / {memos.length}개 반영 중)
              </div>
              {memos.map((memo) => {
                const isEditing = editingMemoKey === memo.item_key;
                return (
                  <div key={memo.item_key} className={`style-rule-card ${memo.enabled ? '' : 'is-off'}`}>
                    <div className="style-rule-top">
                      <div className="style-rule-meta">
                        <span className={`style-pill ${memo.polarity === 'bad' ? 'is-bad' : 'is-ok'}`}>
                          {memo.polarity === 'bad' ? '피할 점' : '닮고 싶은 점'}
                        </span>
                        <span>
                          {memo.company || '합격 글'}
                          {memo.role_group ? ` · ${memo.role_group}` : ''}
                        </span>
                      </div>
                      <div className="style-rule-actions">
                        <button
                          type="button"
                          role="switch"
                          aria-checked={memo.enabled}
                          disabled={busy}
                          className={`style-switch-btn ${memo.enabled ? 'is-on' : ''}`}
                          onClick={() => void toggleMemo(memo)}
                        >
                          {memo.enabled ? '반영 중' : '꺼짐'}
                        </button>
                        {!isEditing && (
                          <>
                            <button
                              type="button"
                              disabled={busy}
                              className="btn style-btn-sm"
                              onClick={() => {
                                setEditingMemoKey(memo.item_key);
                                setMemoDraft(memo.text);
                              }}
                            >
                              <Pencil size={12} aria-hidden="true" /> 고치기
                            </button>
                            <button
                              type="button"
                              disabled={busy}
                              className="style-icon-sm"
                              aria-label="메모 지우기"
                              title="메모 지우기"
                              onClick={() => {
                                if (window.confirm('이 문체 메모를 지울까요?')) {
                                  void saveMemoEdit(memo.item_key, '');
                                }
                              }}
                            >
                              <Trash2 size={13} aria-hidden="true" />
                            </button>
                          </>
                        )}
                      </div>
                    </div>

                    {isEditing ? (
                      <div className="style-inline-edit-row">
                        <label htmlFor={`memo-edit-${memo.item_key}`} className="style-filter-label" style={{ position: 'absolute', width: 1, height: 1, overflow: 'hidden' }}>
                          메모 내용 수정
                        </label>
                        <input
                          id={`memo-edit-${memo.item_key}`}
                          className="input"
                          value={memoDraft}
                          maxLength={300}
                          onChange={(e) => setMemoDraft(e.target.value)}
                          onKeyDown={(e) => {
                            if (e.nativeEvent.isComposing) return;
                            if (e.key === 'Enter') {
                              e.preventDefault();
                              void saveMemoEdit(memo.item_key, memoDraft);
                            } else if (e.key === 'Escape') {
                              setEditingMemoKey(null);
                            }
                          }}
                        />
                        <button
                          type="button"
                          disabled={busy}
                          className="btn solid style-btn-sm"
                          onClick={() => void saveMemoEdit(memo.item_key, memoDraft)}
                        >
                          <Check size={12} aria-hidden="true" /> 저장
                        </button>
                        <button
                          type="button"
                          className="btn style-btn-sm"
                          onClick={() => setEditingMemoKey(null)}
                        >
                          취소
                        </button>
                      </div>
                    ) : (
                      <div className="style-rule-text">{memo.text}</div>
                    )}
                  </div>
                );
              })}
            </div>
          )}

          {/* 최근 내 초안 피드백 */}
          {profile.draft.recent_items.length > 0 && (
            <div className="style-rule-list">
              <div style={{ fontSize: 12.5, fontWeight: 700, color: 'var(--ink)' }}>
                최근 내 초안 피드백
              </div>
              {profile.draft.recent_items.slice(0, 6).map((fb) => (
                <div key={fb.id} className="style-hl-row">
                  <span className="style-hl-text">
                    <strong>
                      {fb.kind === 'ab_choice'
                        ? `A/B (${fb.chosen_style})`
                        : fb.polarity === 'good'
                        ? '좋음'
                        : '어색함'}
                    </strong>{' '}
                    {fb.reason_tag && <span className="style-pill" style={{ marginRight: 5 }}>{fb.reason_tag}</span>}
                    {fb.sentence_text || fb.note || fb.chosen_excerpt}
                  </span>
                  <button
                    type="button"
                    className="style-icon-sm"
                    aria-label="초안 피드백 지우기"
                    title="지우기"
                    onClick={async () => {
                      if (!window.confirm('이 초안 피드백을 지울까요?')) return;
                      try {
                        await api.deleteDraftFeedback(fb.id);
                        const next = await rlhfExtraApi.getProfile();
                        onProfileUpdated(next);
                        onNotify('초안 피드백을 지웠어요.');
                      } catch (e: any) {
                        onNotify(formatSaveError(e, '피드백을 지우지 못했어요.'), true);
                      }
                    }}
                  >
                    <Trash2 size={13} aria-hidden="true" />
                  </button>
                </div>
              ))}
            </div>
          )}

          {/* AI 전달 요약 미리보기 (접이식 — 합격 글 원문 0%) */}
          {profile.prompt_block && (
            <details className="style-prompt-details">
              <summary>AI에게 전달되는 문체 기준 미리 보기 (합격 글 원문 0%)</summary>
              <pre className="style-prompt-pre">{profile.prompt_block}</pre>
            </details>
          )}
        </div>
      )}
    </div>
  );
};
