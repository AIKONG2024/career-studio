import React, { useState } from 'react';
import { RotateCcw } from 'lucide-react';
import { closeRestoredElsewhere, restoredElsewhere } from '../utils/dataEpoch';
import { copyToClipboard } from '../utils/text';
import './BackupSettingsSection.css';

/** 다른 창에서 백업을 되돌리면 이 창은 새로 읽는다. 까닭을 알리고, 저장하지 못한 치던 글을 복사하게 한다. */
export const RestoredElsewhereNotice: React.FC<{ onNotify: (msg: string, isErr?: boolean) => void }> = ({ onNotify }) => {
  const [notice, setNotice] = useState(restoredElsewhere);
  if (!notice) return null;
  const copy = async () => {
    const ok = await copyToClipboard(notice.text);
    onNotify(ok ? '치던 글을 복사했어요.' : '복사하지 못했어요. 아래 글을 직접 골라 복사해 주세요.', !ok);
  };
  return (
    <section className="damaged-banner restored-elsewhere" aria-labelledby="restored-elsewhere-title">
      <div className="damaged-head">
        <RotateCcw size={18} aria-hidden="true" />
        <h2 id="restored-elsewhere-title">다른 창에서 백업을 되돌려서 화면을 새로 읽었어요</h2>
        {notice.text && (
          <button type="button" className="backup-btn damaged-close" onClick={() => void copy()}>
            치던 글 복사
          </button>
        )}
        <button
          type="button"
          className="backup-btn damaged-close"
          onClick={() => {
            closeRestoredElsewhere();
            setNotice(null);
          }}
        >
          닫기
        </button>
      </div>
      {notice.text && (
        <>
          <p className="backup-hint">저장하기 전에 치던 글은 되돌린 자료에 넣지 않았어요. 필요하면 복사해 두세요.</p>
          <p className="backup-hint restored-typed">{notice.text}</p>
        </>
      )}
    </section>
  );
};
