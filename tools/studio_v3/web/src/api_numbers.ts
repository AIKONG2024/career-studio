import { req } from './api';
import type { NumberSchema } from './types_numbers';

let cachedSchema: NumberSchema | null = null;

export async function getNumberSchema(): Promise<NumberSchema> {
  if (cachedSchema) return cachedSchema;
  const data = await req<NumberSchema>('GET', '/sources/number-schema');
  cachedSchema = data;
  return data;
}
