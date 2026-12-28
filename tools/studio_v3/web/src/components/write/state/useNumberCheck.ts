// 글 속 숫자 검사(이 컴퓨터 안에서만 돌아요). 치는 동안에는 늦춰 부르고, 지난 요청의 답은 버려요.
import { useEffect, useState, type DependencyList } from 'react';
import { proposalsApi } from '../../../api_proposals';
import type { NumberCheckReport, PendingProposalItem } from '../../../types_proposals';

export type NumberCheckRequest = Parameters<typeof proposalsApi.checkNumbers>[0];

/** deps 가 바뀌면 build() 의 요청을 delay 뒤에 보내요. build() 가 null 이면 부르지 않아요. */
export function useNumberCheck(
  build: () => NumberCheckRequest | null,
  deps: DependencyList,
  delay: number,
  onReport: (report: NumberCheckReport) => void,
  onFailure?: () => void
): void {
  useEffect(() => {
    const request = build();
    if (!request) return;
    let alive = true;
    const timer = window.setTimeout(() => {
      proposalsApi
        .checkNumbers(request)
        .then((report) => {
          if (alive) onReport(report);
        })
        .catch(() => {
          if (alive) onFailure?.();
        });
    }, delay);
    return () => {
      alive = false;
      window.clearTimeout(timer);
    };
  }, deps);
}

/** 지금 서류의 검사 결과. 요청이 바뀌면 지난 결과는 바로 감춰요. */
export function useDocNumberCheck(request: NumberCheckRequest | null): NumberCheckReport | null {
  const [result, setResult] = useState<{ request: NumberCheckRequest; report: NumberCheckReport } | null>(null);
  useNumberCheck(() => request, [request], 400, (report) => setResult({ request: request!, report }));
  return result && result.request === request ? result.report : null;
}

type ProposalNumberInput =
  | { kind: 'cover'; text: string }
  | { kind: 'cover_plan' | 'career' | 'project'; data: NonNullable<NumberCheckRequest['data']> };

/** 대기 제안의 자료를 찾는 데 필요한 값만 보낸다. 현재 선택한 경험으로 대신 검사하지 않는다. */
export function proposalNumberRequest(
  proposal: PendingProposalItem | null | undefined,
  input: ProposalNumberInput
): NumberCheckRequest | null {
  const { target_id, output_id } = proposal?.target_ref || {};
  if (!proposal?.proposal_id || !target_id || !output_id) return null;
  return { ...input, proposal_id: proposal.proposal_id, target_id, output_id };
}

/** 요청 객체는 같은 편집본을 그리는 동안 유지하고, 카드·안·입력이 바뀔 때 새로 만든다. */
export function useProposalNumberCheck(
  request: NumberCheckRequest | null,
  changed: boolean,
  original: NumberCheckReport | null | undefined
): { report: NumberCheckReport | null | undefined; message?: string } {
  const [result, setResult] = useState<{
    request: NumberCheckRequest;
    report: NumberCheckReport | null;
  } | null>(null);

  useNumberCheck(
    () => request,
    [request],
    300,
    (report) => {
      const valid = report && Number.isFinite(report.total_flagged) &&
        Array.isArray(report.needs_check) && Array.isArray(report.unrecorded);
      setResult({ request: request!, report: valid ? report : null });
    },
    () => setResult({ request: request!, report: null })
  );

  if (!changed) return { report: original };
  if (request && result?.request !== request) {
    return { report: null, message: '고친 글의 숫자를 확인하고 있어요.' };
  }
  if (request && result?.report) return { report: result.report };
  return {
    report: original,
    message: original
      ? '고친 글의 숫자를 확인하지 못했어요. 표시되는 숫자 안내는 초안 원문 기준이에요.'
      : '고친 글의 숫자를 확인하지 못했어요.',
  };
}
