// 서류 쓰는 방 안에서 함께 쓰는 타입
export type SimilarityReport = {
  score: number;
  passed: boolean;
  display_label?: string;
  status_label?: string;
  disclaimer?: string;
  axes: { id: string; label: string; score: number; max: number; note: string }[];
  gaps?: string[];
};

export type UndoInfo = { backupId: string; reason: 'reset' | 'import' | 'redo'; fromCompany?: string; version: string };
