import { Activity } from './motion/Activity';
import React from 'react';
import { AlertTriangle } from 'lucide-react';
import { req } from '../api';
import { BackupRestorePanel } from './BackupRestorePanel';
import './BackupSettingsSection.css';

export interface DamagedNotice {
  reason: 'corrupt' | 'empty';
  folder: string;
}

export const DamagedDataBanner: React.FC<{
  notice: DamagedNotice;
  onClose: () => void;
  onNotify: (msg: string, isErr?: boolean) => void;
}> = ({ notice, onClose, onNotify }) => {
  const [closing, setClosing] = React.useState(false);
  const dismiss = async () => {
    if (closing) return;
    setClosing(true);
    try {
      await req('POST', '/backup/damaged/dismiss', {});
      onClose();
    } catch (e: any) {
      onNotify(e?.message || '알림을 닫지 못했어요.', true);
    } finally { setClosing(false); }
  };
  return (
    <section className="damaged-banner" aria-labelledby="damaged-title">
      <div className="damaged-head">
        <AlertTriangle size={18} aria-hidden="true" />
        <h2 id="damaged-title">
          {notice.reason === 'empty' ? '자료 파일이 비어 있어' : '자료 파일이 깨져서'} 따로 옮겨 두었어요. 백업에서
          되돌려 주세요
        </h2>
        <button type="button" className="backup-btn damaged-close" disabled={closing} onClick={() => void dismiss()}>
          {closing ? <Activity variant="button" label="닫는 중" /> : '닫기'}
        </button>
      </div>
      <p className="backup-hint">
        지금은 빈 자료로 열었어요. 옮겨 둔 파일은 지우지 않아요: <span className="backup-path">{notice.folder}</span>
      </p>
      <BackupRestorePanel autoOpen preselect />
    </section>
  );
};
