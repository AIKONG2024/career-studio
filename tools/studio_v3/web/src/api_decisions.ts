import { enc, req } from './api';
import type { DecisionTypesResponse } from './types_decisions';

export const decisionsApi = {
  getTypes: (params: { outputId?: string; title?: string }) => {
    const pairs: string[] = [];
    if (params.outputId) pairs.push(`output_id=${enc(params.outputId)}`);
    if (params.title !== undefined && params.title.trim() !== '') {
      pairs.push(`title=${enc(params.title.trim())}`);
    }
    const qs = pairs.length ? `?${pairs.join('&')}` : '';
    return req<DecisionTypesResponse>('GET', `/decisions/types${qs}`);
  },
};
