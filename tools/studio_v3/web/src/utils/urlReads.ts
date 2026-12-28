import { useSyncExternalStore } from 'react';
import type { IntelUrlResult } from '../api_target_extra';
import { registerSaveGuard } from './saveGuard';

/** 지원할 곳마다의 '자료 더하기' 칸과 주소를 읽은 결과. 칸을 닫거나 다른 화면에 다녀와도 남아요 */
export interface UrlRead {
  urls: string;
  busy: boolean;
  err: string;
  results: IntelUrlResult[];
  /** 결과가 왔는데 아직 화면에 보이지 않았어요 */
  fresh: boolean;
  /** 이 창이 부른 마지막 실행 */
  runId: string;
  /** 글로 붙여 넣는 칸(제목 · 출처 · 내용). 더한 뒤에만 비워요 */
  title: string;
  url: string;
  text: string;
  /** 글이나 파일을 더하는 중 */
  saving: boolean;
}

/** 칸에 적은 주소를 줄마다 다듬은 목록 */
export const urlList = (urls: string): string[] => urls.split('\n').map((u) => u.trim()).filter(Boolean);

/** '공식 홈페이지로 확인'이 지금 살아 있는지. 고른 그 주소 하나만 남아 있을 때만이에요.
 *  주소를 더하거나 바꾸면 저절로 꺼지고, 다시 골라야 해요 */
export function homeConfirmFor(urls: string, homeFor: string): boolean {
  const list = urlList(urls);
  return Boolean(homeFor) && list.length === 1 && list[0] === homeFor;
}

const NONE: UrlRead = { urls: '', busy: false, err: '', results: [], fresh: false, runId: '', title: '', url: '', text: '', saving: false };
const reads = new Map<string, UrlRead>();
const listeners = new Set<() => void>();

export const urlRead = (targetId: string): UrlRead => reads.get(targetId) || NONE;

export const hasPasted = (read: UrlRead): boolean => Boolean((read.title + read.url + read.text).trim());

/** 아직 읽어 보지 않은 주소가 있는지. 읽지 못했다고 남은 주소는 이미 알린 것이에요 */
const hasNewUrl = (read: UrlRead): boolean =>
  !read.busy && read.urls.split('\n').some((u) => u.trim() && !read.results.some((r) => r.url === u.trim()));

// 보내지 않은 글은 이 창에만 있어요: 창을 닫거나 새로 읽기 전에 물어요
const guard = { keptOnMove: true, place: '지원할 곳의 ‘내가 찾은 자료 더하기’', isDirty: () => Array.from(reads.values()).some((read) => hasPasted(read) || hasNewUrl(read)) };

export function setUrlRead(targetId: string, patch: Partial<UrlRead>): void {
  registerSaveGuard('user-intel', guard);   // saveGuard 와 서로 불러와서, 파일을 읽는 차례에 기대지 않고 여기서 걸어요
  reads.set(targetId, { ...urlRead(targetId), ...patch });
  listeners.forEach((fn) => fn());
}

/** 지운 지원할 곳에 적던 것은 비워요 */
export function forgetUrlRead(targetId: string): void {
  reads.delete(targetId);
  listeners.forEach((fn) => fn());
}

/** 고른 값이 바뀔 때만 다시 그려요 */
export function useUrlRead<T>(targetId: string, pick: (read: UrlRead) => T): T {
  return useSyncExternalStore(
    (fn) => {
      listeners.add(fn);
      return () => listeners.delete(fn);
    },
    () => pick(urlRead(targetId))
  );
}

// 알림의 '보러 가기'로 결과를 보러 온 지원할 곳. 그 화면이 열리면 한 번 읽고 비워요
let lookingAt = '';
export const askUrlLook = (targetId: string): void => { lookingAt = targetId; };
export function takeUrlLook(targetId: string): boolean {
  if (lookingAt !== targetId) return false;
  lookingAt = '';
  return true;
}
