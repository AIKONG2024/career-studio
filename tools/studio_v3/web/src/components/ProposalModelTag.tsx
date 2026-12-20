import React from 'react';
import './ProposalModelTag.css';

interface Props {
  agent?: string | null;
  model?: string | null;
}

export const ProposalModelTag: React.FC<Props> = ({ agent, model }) => {
  const cleanModel = String(model || '').trim();
  if (!cleanModel) return null;

  const aid = String(agent || '').trim().toLowerCase();
  const prefix =
    aid === 'codex' ? 'Codex' : aid === 'claude' ? 'Claude' : aid === 'gemini' ? 'Gemini' : 'AI';
  const label = `${prefix} · ${cleanModel}`;

  return (
    <span
      className="proposal-model-tag"
      title={`이 초안을 답한 모델: ${label}`}
      aria-label={`답한 모델 ${label}`}
    >
      <span className="proposal-model-tag-text">{label}</span>
    </span>
  );
};
