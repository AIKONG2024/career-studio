// 내 경험 화면의 파일 가져오기 · 상세 첨부 업로드 훅(useSourceImport).
// 진행·완료 상태는 세션 메모리 저장소(sourceImportStore)에 두어 다른 탭을 다녀와도 이어진다.
import { useCallback, useEffect, useRef } from 'react';
import type React from 'react';
import type { SourceItem, SourceKind } from '../../../types';
import {
  claimPendingImport,
  dismissCompletedBatchImports,
  registerSourceImportSink,
  runBatchFileImport,
  runDetailAttachmentsUpload,
  setSourceExtractWarning,
  useSourceImportStore,
} from '../../../utils/sourceImportStore';

interface Args {
  filterKind: SourceKind;
  onRefresh: () => Promise<void>;
  onNotify: (msg: string, isErr?: boolean | undefined) => void;
  pendingImport: File[] | null | undefined;
  onImportStarted: (() => void) | undefined;
  activeSourceRef: React.MutableRefObject<SourceItem | null>;
  acceptFiles: (saved: SourceItem) => boolean;
  setConfirmEmptyAlert: React.Dispatch<React.SetStateAction<string>>;
}

export function useSourceImport({
  filterKind,
  onRefresh,
  onNotify,
  pendingImport,
  onImportStarted,
  activeSourceRef,
  acceptFiles,
  setConfirmEmptyAlert,
}: Args) {
  const { batchItems, uploadingAttBySource, extractWarningBySource } = useSourceImportStore();

  const callbacksRef = useRef({ acceptFiles, onRefresh, onNotify, setConfirmEmptyAlert, filterKind });
  callbacksRef.current = { acceptFiles, onRefresh, onNotify, setConfirmEmptyAlert, filterKind };

  useEffect(() => {
    return registerSourceImportSink({
      acceptFiles: (saved) => callbacksRef.current.acceptFiles(saved),
      onRefresh: () => callbacksRef.current.onRefresh(),
      onNotify: (msg, isErr) => callbacksRef.current.onNotify(msg, isErr),
      onClearEmptyAlert: () => callbacksRef.current.setConfirmEmptyAlert(''),
    });
  }, []);

  const handleBatchFileImport = useCallback(async (fileList: FileList | File[] | null | undefined) => {
    await runBatchFileImport(fileList, {
      filterKind: callbacksRef.current.filterKind,
      onRefresh: callbacksRef.current.onRefresh,
      onNotify: callbacksRef.current.onNotify,
    });
  }, []);

  useEffect(() => {
    if (!pendingImport || !claimPendingImport(pendingImport)) return;
    onImportStarted?.();
    void handleBatchFileImport(pendingImport);
  }, [pendingImport, onImportStarted, handleBatchFileImport]);

  const handleDetailAttachmentsUpload = useCallback(
    async (fileList: FileList | File[] | null | undefined) => {
      const cur = activeSourceRef.current;
      if (!cur || !fileList) return;
      await runDetailAttachmentsUpload(cur.id, fileList, {
        onRefresh: callbacksRef.current.onRefresh,
        onNotify: callbacksRef.current.onNotify,
      });
    },
    [activeSourceRef]
  );

  return {
    batchImportItems: batchItems,
    uploadingAttBySource,
    extractWarningBySource,
    dismissBatchImport: dismissCompletedBatchImports,
    setSourceExtractWarning,
    handleBatchFileImport,
    handleDetailAttachmentsUpload,
  };
}
