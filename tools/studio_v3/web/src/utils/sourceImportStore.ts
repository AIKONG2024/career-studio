// 내 경험의 여러 파일 가져오기와 상세 첨부 올리기 진행·완료 상태를 세션 메모리에만 보관한다.
// SourcesSpace 를 언마운트(다른 탭 이동)했다 돌아와도 진행률, 올리는 파일명, 완료 목록을 이어 보여 준다.
import { useEffect, useState } from 'react';
import { api } from '../api';
import { sourcesExtraApi } from '../api_sources';
import type { SourceItem, SourceKind } from '../types';
import type { BatchImportItem } from '../components/MultiFileImportPanel';
import { SPLIT_MIN } from '../components/sources/constants';
import { olderOutputVersion } from '../components/write/pure';
import { titleFromFilename } from './sourceNumbersExtract';
import { startLocalJob } from './localActivity';

export interface SourceImportSnapshot {
  batchItems: BatchImportItem[];
  uploadingAttBySource: Record<string, string>;
  extractWarningBySource: Record<string, string>;
}

export interface SourceImportSink {
  acceptFiles: (saved: SourceItem) => boolean;
  onRefresh: () => Promise<void>;
  onNotify: (msg: string, isErr?: boolean) => void;
  onClearEmptyAlert: () => void;
}

type Listener = (snap: SourceImportSnapshot) => void;

let snapshot: SourceImportSnapshot = {
  batchItems: [],
  uploadingAttBySource: {},
  extractWarningBySource: {},
};

const listeners = new Set<Listener>();
const activeUploadSources = new Set<string>();
const activeBatchSignatures = new Set<string>();
const latestSavedBySource = new Map<string, Pick<SourceItem, 'updated_at' | 'attachments'>>();
let handledPendingImports = new WeakSet<File[]>();

/** 현재 마운트된 SourcesSpace 의 콜백(언마운트 시 해제) */
let mountedSink: SourceImportSink | null = null;
/** 언마운트 뒤에도 App 수준의 목록 새로고침과 알림은 이어 받을 수 있게 마지막 콜백을 보관한다 */
let lastGlobalCallbacks: Pick<SourceImportSink, 'onRefresh' | 'onNotify'> | null = null;

function emit() {
  for (const fn of listeners) {
    try {
      fn(snapshot);
    } catch {
      // ignore subscriber errors
    }
  }
}

function updateSnapshot(patch: Partial<SourceImportSnapshot>) {
  snapshot = { ...snapshot, ...patch };
  emit();
}

function fileSignature(file: File): string {
  return `${file.name}:${file.size}:${file.lastModified}`;
}

export function getSourceImportSnapshot(): SourceImportSnapshot {
  return snapshot;
}

export function isSourceUploading(sourceId: string): boolean {
  return Boolean(sourceId) && activeUploadSources.has(sourceId);
}

export function useSourceImportStore(): SourceImportSnapshot {
  const [state, setState] = useState<SourceImportSnapshot>(snapshot);
  useEffect(() => {
    setState(snapshot);
    listeners.add(setState);
    return () => {
      listeners.delete(setState);
    };
  }, []);
  return state;
}

export function registerSourceImportSink(sink: SourceImportSink): () => void {
  mountedSink = sink;
  lastGlobalCallbacks = { onRefresh: sink.onRefresh, onNotify: sink.onNotify };
  return () => {
    if (mountedSink === sink) mountedSink = null;
  };
}

export function claimPendingImport(files: File[]): boolean {
  if (handledPendingImports.has(files)) return false;
  handledPendingImports.add(files);
  return true;
}

export function dismissCompletedBatchImports(): void {
  const running = snapshot.batchItems.filter((it) => it.status === 'queued' || it.status === 'working');
  if (running.length === snapshot.batchItems.length) return;
  updateSnapshot({ batchItems: running });
}

export function setSourceExtractWarning(sourceId: string, warning: string): void {
  if (!sourceId) return;
  const trimmed = warning.trim();
  if (!trimmed) {
    if (!(sourceId in snapshot.extractWarningBySource)) return;
    const next = { ...snapshot.extractWarningBySource };
    delete next[sourceId];
    updateSnapshot({ extractWarningBySource: next });
    return;
  }
  if (snapshot.extractWarningBySource[sourceId] === trimmed) return;
  updateSnapshot({
    extractWarningBySource: { ...snapshot.extractWarningBySource, [sourceId]: trimmed },
  });
}

export function noteSourceAttachmentsSynced(saved: SourceItem): void {
  const prev = latestSavedBySource.get(saved.id);
  if (prev && olderOutputVersion(saved.updated_at, prev.updated_at)) return;
  // 늦게 도착한 상세 조회에 필요한 값만 잠시 둔다. 경험 원문은 보관하지 않는다.
  latestSavedBySource.delete(saved.id);
  latestSavedBySource.set(saved.id, { updated_at: saved.updated_at, attachments: saved.attachments });
  if (latestSavedBySource.size > 64) latestSavedBySource.delete(latestSavedBySource.keys().next().value!);
}

/**
 * 카드를 열 때 방금 완료된 첨부 업로드 결과가 서버 응답보다 최신이면 첨부 목록만 안전하게 반영한다.
 * 서버 응답이 이미 같거나 더 최신이면 캐시를 비운다.
 */
export function reconcileOpenedSourceAttachments(opened: SourceItem): SourceItem {
  const cached = latestSavedBySource.get(opened.id);
  if (!cached) return opened;
  if (olderOutputVersion(opened.updated_at, cached.updated_at)) {
    return { ...opened, attachments: cached.attachments };
  }
  latestSavedBySource.delete(opened.id);
  return opened;
}

function getRefresh(fallback?: () => Promise<void>) {
  return mountedSink?.onRefresh ?? lastGlobalCallbacks?.onRefresh ?? fallback;
}

function getNotify(fallback?: (msg: string, isErr?: boolean) => void) {
  return mountedSink?.onNotify ?? lastGlobalCallbacks?.onNotify ?? fallback;
}

export async function runBatchFileImport(
  fileList: FileList | File[] | null | undefined,
  options: {
    filterKind: SourceKind;
    onRefresh?: () => Promise<void>;
    onNotify?: (msg: string, isErr?: boolean) => void;
  }
): Promise<void> {
  if (!fileList) return;
  const rawFiles = Array.from(fileList).filter(Boolean);
  if (rawFiles.length === 0) return;

  const seenInCall = new Set<string>();
  const uniqueFiles: { file: File; sig: string }[] = [];
  let skippedDuplicates = 0;

  for (const file of rawFiles) {
    const sig = fileSignature(file);
    if (activeBatchSignatures.has(sig) || seenInCall.has(sig)) {
      skippedDuplicates += 1;
      continue;
    }
    seenInCall.add(sig);
    uniqueFiles.push({ file, sig });
  }

  if (uniqueFiles.length === 0) {
    getNotify(options.onNotify)?.('이미 가져오고 있는 파일이에요.');
    return;
  }

  for (const { sig } of uniqueFiles) activeBatchSignatures.add(sig);

  const stamp = Date.now();
  const batch: BatchImportItem[] = uniqueFiles.map(({ file }, idx) => ({
    id: `imp-${stamp}-${idx}-${Math.random().toString(36).slice(2, 6)}`,
    filename: file.name,
    status: 'queued',
    message: '차례를 기다리는 중이에요…',
  }));

  const prevRunning = snapshot.batchItems.some((it) => it.status === 'queued' || it.status === 'working');
  updateSnapshot({
    batchItems: prevRunning ? [...snapshot.batchItems, ...batch] : batch,
  });

  const updateRow = (rowId: string, patch: Partial<BatchImportItem>) => {
    updateSnapshot({
      batchItems: snapshot.batchItems.map((it) => (it.id === rowId ? { ...it, ...patch } : it)),
    });
  };

  const finishJob = startLocalJob({
    label: uniqueFiles.length === 1 ? `'${uniqueFiles[0].file.name}' 파일 가져오기` : `파일 ${uniqueFiles.length}개 가져오기`,
    where: { space: 'sources', sourceId: null },
  });

  let okCount = 0;
  let errCount = 0;

  try {
    for (let i = 0; i < uniqueFiles.length; i++) {
      const { file, sig } = uniqueFiles[i];
      const rowId = batch[i].id;
      updateRow(rowId, { status: 'working', message: '파일에서 글자를 읽고 경험 카드를 만드는 중이에요…' });
      try {
        const ext = await api.extractFileText(file);
        const created = await api.createSource({
          kind: options.filterKind,
          title: titleFromFilename(ext.filename || file.name),
          status: 'draft',
          blocks: { raw_text: ext.text },
        });
        let attNote = '원본 파일도 함께 붙였어요.';
        try {
          const uploaded = await sourcesExtraApi.uploadSourceFileWithInfo(created.id, file);
          noteSourceAttachmentsSynced(uploaded);
        } catch (attErr: any) {
          attNote = `원문은 넣었지만 원본 첨부에 실패했어요: ${attErr?.message || '오류'}`;
        }
        okCount += 1;
        const kept = Array.from(ext.text || '').length;
        updateRow(rowId, {
          status: 'done',
          sourceId: created.id,
          canSplit: Array.from((ext.text || '').trim()).length >= SPLIT_MIN,
          message:
            (ext.chars > kept
              ? `글이 길어(${ext.chars.toLocaleString()}자) 앞의 ${kept.toLocaleString()}자만 ‘가져온 원문 · 내 말’ 칸에 넣었어요. `
              : `${kept.toLocaleString()}자를 ‘가져온 원문 · 내 말’ 칸에 넣었어요. `) + attNote,
        });
      } catch (e: any) {
        errCount += 1;
        updateRow(rowId, {
          status: 'error',
          message: e?.message || '파일에서 글자를 읽지 못했어요.',
        });
      } finally {
        activeBatchSignatures.delete(sig);
      }
    }

    try {
      await getRefresh(options.onRefresh)?.();
    } catch {
      // 목록 새로고침 실패는 가져오기 결과 자체를 가리지 않는다
    }

    const notify = getNotify(options.onNotify);
    const dupSuffix = skippedDuplicates > 0 ? ` (중복 ${skippedDuplicates}개는 건너뛰었어요)` : '';
    if (okCount > 0 && errCount === 0) {
      notify?.(
        `${okCount}개 파일을 경험 카드로 가져왔어요. 경험이 여러 개 든 파일이면 ‘카드로 나누기’를 눌러 보세요.${dupSuffix}`
      );
    } else if (okCount > 0 && errCount > 0) {
      notify?.(`${okCount}개 가져오고 ${errCount}개는 실패했어요. 위 목록에서 실패 이유를 확인해 주세요.${dupSuffix}`, true);
    } else if (errCount > 0) {
      notify?.(`${errCount}개 파일을 가져오지 못했어요. 위 목록에서 이유를 확인해 주세요.`, true);
    }
  } finally {
    for (const { sig } of uniqueFiles) activeBatchSignatures.delete(sig);
    finishJob();
  }
}

export async function runDetailAttachmentsUpload(
  sourceId: string,
  fileList: FileList | File[] | null | undefined,
  options?: {
    onRefresh?: () => Promise<void>;
    onNotify?: (msg: string, isErr?: boolean) => void;
  }
): Promise<void> {
  if (!sourceId || !fileList) return;
  const rawFiles = Array.from(fileList).filter(Boolean);
  if (rawFiles.length === 0) return;

  if (activeUploadSources.has(sourceId)) {
    getNotify(options?.onNotify)?.('이미 이 카드에 첨부 파일을 올리고 있어요. 끝난 뒤에 다시 올려 주세요.');
    return;
  }

  const seen = new Set<string>();
  const files: File[] = [];
  for (const f of rawFiles) {
    const sig = fileSignature(f);
    if (seen.has(sig)) continue;
    seen.add(sig);
    files.push(f);
  }
  if (files.length === 0) return;

  activeUploadSources.add(sourceId);
  const setUploadingName = (name: string | null) => {
    if (name === null) {
      if (!(sourceId in snapshot.uploadingAttBySource)) return;
      const next = { ...snapshot.uploadingAttBySource };
      delete next[sourceId];
      updateSnapshot({ uploadingAttBySource: next });
      return;
    }
    updateSnapshot({
      uploadingAttBySource: { ...snapshot.uploadingAttBySource, [sourceId]: name },
    });
  };

  // 새 업로드를 시작하면 이전 추출 경고는 비우고 이번 결과로 갱신한다
  setSourceExtractWarning(sourceId, '');

  const finishJob = startLocalJob({
    label: files.length === 1 ? `'${files[0].name}' 첨부 올리기` : `첨부 파일 ${files.length}개 올리기`,
    where: { space: 'sources', sourceId },
  });

  const warnings: string[] = [];
  try {
    for (const f of files) {
      setUploadingName(f.name);
      try {
        const { upload_extract: extractInfo, ...saved } = await sourcesExtraApi.uploadSourceFileWithInfo(sourceId, f);
        noteSourceAttachmentsSynced(saved);
        if (mountedSink?.acceptFiles(saved)) {
          mountedSink.onClearEmptyAlert();
        }
        try {
          await getRefresh(options?.onRefresh)?.();
        } catch {
          // 목록 새로고침 실패가 첨부 완료 알림을 막지 않게 한다
        }
        const notify = getNotify(options?.onNotify);
        if (extractInfo?.warning) {
          warnings.push(`'${f.name}': ${extractInfo.warning}`);
        } else if (extractInfo?.attempted && extractInfo.chars > 0) {
          notify?.(`'${f.name}' 증빙을 첨부했어요. (${extractInfo.chars.toLocaleString()}자 읽음)`);
        } else {
          notify?.(`'${f.name}' 증빙을 첨부했어요.`);
        }
      } catch (err: any) {
        getNotify(options?.onNotify)?.(`'${f.name}' 첨부 실패: ${err?.message || '파일을 올리지 못했어요.'}`, true);
      }
    }
  } finally {
    activeUploadSources.delete(sourceId);
    setUploadingName(null);
    finishJob();
  }

  if (warnings.length > 0) {
    const joined = warnings.join(' ');
    setSourceExtractWarning(sourceId, joined);
    getNotify(options?.onNotify)?.(joined);
  }
}

/** 격리 테스트 전용 초기화 함수 */
export function __resetSourceImportStoreForTest(): void {
  snapshot = {
    batchItems: [],
    uploadingAttBySource: {},
    extractWarningBySource: {},
  };
  activeUploadSources.clear();
  activeBatchSignatures.clear();
  latestSavedBySource.clear();
  handledPendingImports = new WeakSet<File[]>();
  mountedSink = null;
  lastGlobalCallbacks = null;
  emit();
}
