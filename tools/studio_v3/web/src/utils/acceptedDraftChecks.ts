import type { ChatMessage, ChatPatch } from '../types';
import type { DraftChecksResult } from '../types_decisions';
import type { StyleCheckResult } from '../types_style_types';

export interface AcceptedDraftChecksSnapshot {
  checks?: DraftChecksResult | null;
  styleCheck?: StyleCheckResult | null;
  acceptedText: string;
  wasEditedOnAccept?: boolean;
}

type VariantPatch = ChatPatch & { chosen_variant?: unknown; choice?: unknown };

function variantKey(value: unknown): 'a' | 'b' | undefined {
  const key = typeof value === 'string' ? value.trim().toLowerCase() : undefined;
  if (key === 'a' || key === 'b') return key;
}

function acceptedDraft(patch: VariantPatch) {
  if (patch.kind === 'v3-cover-draft') return patch.data;
  // 예전 기록은 choice를 쓰거나, 표식이 없으면 첫 번째 글을 보여 줬다.
  const key = variantKey(patch.chosen_variant) ?? variantKey(patch.choice) ?? 'a';
  if (patch.kind === 'v3-cover-compare') return patch.data?.slots?.[key];
  if (patch.kind === 'v3-cover-ab') return patch.data?.[`variant_${key}`];
}

/** 대화에서 최근에 받은 자소서의 점검과 점검 당시 본문을 꺼낸다. */
export function extractLastAcceptedDraftChecks(messages: ChatMessage[]): AcceptedDraftChecksSnapshot | null {
  for (let i = messages.length - 1; i >= 0; i--) {
    const message = messages[i];
    const patches = Array.isArray(message?.patches) ? message.patches : [];
    for (let j = patches.length - 1; j >= 0; j--) {
      const patch = patches[j];
      if (!patch || (patch.proposal_status !== 'accepted' && patch.proposal_status !== 'edited')) continue;
      const draft = acceptedDraft(patch);
      if (draft && (draft.decision_checks || draft.style_check)) {
        return {
          checks: draft.decision_checks || null,
          styleCheck: draft.style_check || null,
          acceptedText: String(draft.text || ''),
          wasEditedOnAccept: patch.proposal_status === 'edited',
        };
      }
    }
  }
  return null;
}

export function acceptedDraftChecksAreStale(snapshot: AcceptedDraftChecksSnapshot, currentText: string): boolean {
  return Boolean(snapshot.wasEditedOnAccept || (
    snapshot.acceptedText && currentText.trim() !== snapshot.acceptedText.trim()
  ));
}
