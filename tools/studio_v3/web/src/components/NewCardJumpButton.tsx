import React from 'react';
import { ArrowDown } from 'lucide-react';
import './NewCardJumpButton.css';

interface Props {
  label: string;
  onClick: () => void;
}

export const NewCardJumpButton: React.FC<Props> = ({ label, onClick }) => {
  return (
    <div className="new-jump-wrap" role="status" aria-live="polite">
      <button type="button" className="new-jump-btn" onClick={onClick}>
        <span>{label}</span>
        <ArrowDown size={13} aria-hidden="true" />
      </button>
    </div>
  );
};
