import { enc, req } from './api';
import type { IntelUrlResult } from './api_target_extra';

export interface BackgroundRunItem {
  run_id: string;
  scope_key: string;
  mode: 'source_chat' | 'target_intel' | 'write' | 'collect_intel';
  agent_id: string;
  target_id: string;
  source_id: string;
  output_id: string;
  doc_kind: 'source' | 'intel' | 'cover' | 'resume' | 'portfolio' | string;
  company: string;
  label: string;
  status: 'running' | 'done' | 'error' | 'cancelled';
  started_at: string;
  elapsed_sec?: number;
  finished_at: string;
  error_message: string;
  has_proposals: boolean;
  unread: boolean;
  /** 자료 모으기 실행의 지금 단계와 온 글의 제목 */
  stage?: string;
  found?: string[];
  /** 끝난 '주소로 읽어 오기'의 주소마다의 결과 */
  results?: IntelUrlResult[];
}

export interface BackgroundRunsResponse {
  active: BackgroundRunItem[];
  recent: BackgroundRunItem[];
}

export const runsApi = {
  list: () => req<BackgroundRunsResponse>('GET', '/ai/runs'),
  ack: (runId: string) => req<{ ok: boolean }>('POST', `/ai/runs/${enc(runId)}/ack`, {}),
  cancel: (runId: string) => req<{ cancelled: boolean }>('POST', `/ai/cancel/${enc(runId)}`, {}),
};

export function formatRunTitle(run: Pick<BackgroundRunItem, 'company' | 'label'>): string {
  const co = (run.company || '').trim();
  const lb = (run.label || '').trim();
  if (co && lb) return lb.startsWith(co) ? lb : `${co} ${lb}`;
  return co || lb || 'AI 작업';
}
