import { req } from './api';
import type { OutputItem } from './types';

export interface HistoryItem {
  id: string;
  text: string;
  saved_at: string;
}

export const historyApi = {
  list: (oid: string) => req<{ items: HistoryItem[] }>('GET', `/outputs/${encodeURIComponent(oid)}/history`),
  restore: (oid: string, hid: string, expected_updated_at?: string) =>
    req<OutputItem>('POST', `/outputs/${encodeURIComponent(oid)}/history/${encodeURIComponent(hid)}/restore`, {
      expected_updated_at,
    }),
};
