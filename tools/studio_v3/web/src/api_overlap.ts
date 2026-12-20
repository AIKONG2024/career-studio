import { req } from './api';
import type { OverlapCheckResult } from './types_overlap';

export function checkOverlap(payload: { output_id?: string; text?: string }): Promise<OverlapCheckResult> {
  return req<OverlapCheckResult>('POST', '/overlap/check', payload);
}
