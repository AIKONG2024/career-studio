export interface SourceNumber {
  id: string;
  value: string;
  meaning: string;
  basis: string;
  checked: string;
  public: string;
}

export interface NumberSchemaField {
  key: string;
  label: string;
  kind?: string;
  need?: string;
  ask?: string;
  choices_from?: string;
}

export interface NumberSchema {
  id_prefix: string;
  checks: string[];
  publics: string[];
  hint: string;
  fields: NumberSchemaField[];
}
