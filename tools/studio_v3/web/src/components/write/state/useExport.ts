// PDF · 지원서 한 벌 내보내기와 진행 알림
import { useEffect, useRef, useState } from 'react';
import { api } from '../../../api';
import { downloadApplicationBundle, makeSafeDocFilename } from '../../../api_bundle';
import type { TargetItem, V3Settings } from '../../../types';
import type { ExportBannerState } from '../../ExportProgressBanner';

interface Args {
  target: TargetItem;
  profile: V3Settings['profile'];
  onNotify: (msg: string, isErr?: boolean) => void;
  /** 고치던 서류를 먼저 저장해요. 못 했으면 false. */
  prepareDocumentAction: () => Promise<boolean>;
}

export function useExport({ target, profile, onNotify, prepareDocumentAction }: Args) {
  const [exporting, setExporting] = useState(false);
  const [exportBanner, setExportBanner] = useState<ExportBannerState>({ phase: 'idle', label: '' });
  const exportTimerRef = useRef<number | null>(null);

  useEffect(() => {
    setExportBanner({ phase: 'idle', label: '' });
  }, [target.id]);

  useEffect(() => {
    return () => {
      if (exportTimerRef.current !== null) {
        window.clearInterval(exportTimerRef.current);
        exportTimerRef.current = null;
      }
    };
  }, []);

  const startExportProgress = (label: string, hint: string) => {
    if (exportTimerRef.current !== null) {
      window.clearInterval(exportTimerRef.current);
      exportTimerRef.current = null;
    }
    const started = Date.now();
    setExportBanner({ phase: 'working', label, elapsedSec: 0, hint });
    exportTimerRef.current = window.setInterval(() => {
      const sec = Math.floor((Date.now() - started) / 1000);
      setExportBanner((prev) => (prev.phase === 'working' ? { ...prev, elapsedSec: sec } : prev));
    }, 500);
  };

  const stopExportTimer = () => {
    if (exportTimerRef.current !== null) {
      window.clearInterval(exportTimerRef.current);
      exportTimerRef.current = null;
    }
  };

  const handleExportPdf = async (kind: 'resume-pdf' | 'resume-html' | 'portfolio-pdf' | 'portfolio-html', oid: string, fname: string) => {
    if (kind.endsWith('-pdf') && !(profile?.name || '').trim()) {
      if (!window.confirm('이름이 비어 있어요. 이름 자리가 빈 채로 PDF를 만들까요?')) return;
    }
    if (exporting || !(await prepareDocumentAction())) return;
    const isPdf = kind.endsWith('-pdf');
    const docLabel = kind.startsWith('resume') ? '맞춤 이력서 A4 PDF' : '16:9 포트폴리오 PDF';
    setExporting(true);
    if (isPdf) {
      startExportProgress(docLabel, '보통 5~10초쯤 걸려요. 다 되면 브라우저 다운로드 폴더에 자동으로 저장돼요.');
    }
    try {
      const result = await api.downloadExport(kind, oid, fname);
      stopExportTimer();
      if (result === 'cancelled' || result === 'handed-off') {
        setExportBanner({ phase: 'idle', label: '' });
        return;
      }
      if (isPdf) {
        setExportBanner({
          phase: 'done',
          label: docLabel,
          filename: fname,
          hint: result === 'saved' ? '고른 위치에 PDF를 저장했어요.' : '브라우저의 다운로드 목록에서 PDF를 확인해 주세요.',
        });
        onNotify(result === 'saved' ? 'PDF를 저장했어요.' : `'${fname}' 파일을 브라우저로 보냈어요.`);
      }
    } catch (e: any) {
      stopExportTimer();
      const errMsg = e?.message || 'PDF를 만들지 못했어요.';
      if (isPdf) {
        setExportBanner({
          phase: 'error',
          label: docLabel,
          error: `${errMsg} 옆의 '미리보기'를 열어 인쇄(Mac은 ⌘P · 윈도우는 Ctrl+P)로 PDF를 저장할 수도 있어요.`,
        });
      }
      onNotify(errMsg, true);
    } finally {
      setExporting(false);
    }
  };

  const handleExportBundle = async () => {
    if (exporting) return;
    if (!(profile?.name || '').trim()) {
      if (!window.confirm('이름이 비어 있어요. 이름 자리가 빈 채로 지원서 한 벌을 만들까요?')) return;
    }
    if (!(await prepareDocumentAction())) return;
    const zipName = makeSafeDocFilename(target.company, '지원서한벌', 'zip');
    setExporting(true);
    startExportProgress(
      '지원서 한 벌(자소서 · 이력서 PDF · 포트폴리오 PDF)',
      '이력서와 포트폴리오 PDF를 함께 만드는 중이라 보통 10~20초쯤 걸려요. 다 되면 브라우저 다운로드 폴더에 ZIP 파일 하나로 저장돼요.'
    );
    try {
      const res = await downloadApplicationBundle(target.id, zipName);
      stopExportTimer();
      if (res.native === 'cancelled' || res.native === 'handed-off') {
        setExportBanner({ phase: 'idle', label: '' });
        return;
      }
      setExportBanner({
        phase: 'done',
        label: '지원서 한 벌 묶음',
        filename: res.filename,
        hint: `자소서 글 파일(.txt)과 이력서·포트폴리오 PDF(총 ${res.fileCount}개 파일)를 묶었어요. 저장한 파일의 압축을 풀어 사용해 주세요.`,
      });
      onNotify(`'${res.filename}' 한 벌 묶음을 만들었어요.`);
    } catch (e: any) {
      stopExportTimer();
      const errMsg = e?.message || '지원서 한 벌 묶음을 만들지 못했어요.';
      setExportBanner({
        phase: 'error',
        label: '지원서 한 벌 묶음',
        error: errMsg,
      });
      onNotify(errMsg, true);
    } finally {
      setExporting(false);
    }
  };

  const dismissExportBanner = () => setExportBanner({ phase: 'idle', label: '' });

  return { exporting, exportBanner, dismissExportBanner, handleExportPdf, handleExportBundle };
}
