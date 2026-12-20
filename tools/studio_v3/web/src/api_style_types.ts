import { enc, req } from './api';
import type { StyleTypeRecommendation } from './types_style_types';

export const styleTypesApi = {
  recommend: (params: { outputId?: string; title?: string }) => {
    const pairs: string[] = [];
    if (params.outputId) pairs.push(`output_id=${enc(params.outputId)}`);
    if (params.title !== undefined && params.title.trim() !== '') {
      pairs.push(`title=${enc(params.title.trim())}`);
    }
    const qs = pairs.length ? `?${pairs.join('&')}` : '';
    return req<StyleTypeRecommendation>('GET', `/rlhf/style-types${qs}`);
  },
};
