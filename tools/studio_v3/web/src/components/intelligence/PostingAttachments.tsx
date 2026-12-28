import { useEffect, useId, useRef, useState, type DragEvent } from 'react';
import { ImagePlus, RotateCcw } from 'lucide-react';
import { Activity } from '../motion/Activity';
import './PostingAttachments.css';

export type PostingAttachmentsProps = {
  disabled?: boolean;
  read: (file: File, signal: AbortSignal) => Promise<{ text: string; warnings: string[] }>;
  /** 이미지 한 장을 읽을 때마다 한 번. 읽은 글만 넘기고 파일 이름은 넘기지 않는다 */
  onAdd: (text: string) => void;
  onBusy: (busy: boolean) => void;
};

type Handlers = Pick<PostingAttachmentsProps, 'read' | 'onAdd' | 'onBusy'>;
type Note = { name: string; message: string };
export type BatchView = {
  busy: boolean;
  /** 지금 읽는 차례(1부터)와 이번에 읽을 장수 */
  at: number;
  total: number;
  added: number;
  stopped: boolean;
  notes: Note[];
  /** 다시 읽어 볼 수 있는 이미지 */
  left: File[];
};

const TYPES = ['image/png', 'image/jpeg', 'image/webp'];
export const MAX_BYTES = 8 * 1024 * 1024;
export const MAX_FILES = 6;
export const IDLE: BatchView = { busy: false, at: 0, total: 0, added: 0, stopped: false, notes: [], left: [] };

const nameOf = (file: File) => file.name || '붙여 넣은 이미지';

/** 읽을 수 있는 이미지와 그렇지 않은 까닭을 나눈다 */
export function sortImages(files: File[]) {
  const images: File[] = [];
  const notes: Note[] = [];
  for (const file of files) {
    const message = !TYPES.includes(file.type) ? 'PNG, JPEG, WebP 이미지만 읽을 수 있어요.'
      : !file.size ? '빈 파일이에요.'
      : file.size > MAX_BYTES ? '8MB를 넘어요. 크기를 줄이거나 나눠 주세요.'
      : images.length >= MAX_FILES ? `한 번에 ${MAX_FILES}장까지 읽어요. 다음에 이어서 넣어 주세요.`
      : '';
    if (message) notes.push({ name: nameOf(file), message });
    else images.push(file);
  }
  return { images, notes };
}

/** 프로그램이 한국어로 알려 준 까닭만 그대로 보인다 */
const reasonOf = (error: unknown) =>
  error instanceof Error && /[가-힣]/.test(error.message) ? error.message : '이미지를 읽지 못했어요. 다시 해 보세요.';

/** 이미지를 한 장씩 차례로 읽는다. 한 번에 한 묶음만 돌고, 멈춘 뒤에 온 답은 버린다 */
export function createImageBatch(publish: (view: BatchView) => void) {
  let view = IDLE;
  let run: { abort: AbortController; queue: File[]; failed: File[]; onBusy: Handlers['onBusy'] } | null = null;
  const show = (next: Partial<BatchView>) => publish((view = { ...view, ...next }));

  async function start(files: File[], { read, onAdd, onBusy }: Handlers) {
    if (run || !files.length) return;
    const { images, notes } = sortImages(files);
    // 읽을 것이 없으면 앞서 못 읽은 이미지는 다시 읽을 수 있게 남긴다
    if (!images.length) return show({ added: 0, stopped: false, notes });

    const abort = new AbortController();
    const { signal } = abort;
    const mine = (run = { abort, queue: [...images], failed: [] as File[], onBusy });
    // read 가 멈춤 신호를 듣지 않아도 바로 놓아준다
    const aborted = new Promise<never>((_, reject) => {
      signal.addEventListener('abort', () => reject(signal.reason), { once: true });
    });
    aborted.catch(() => {});

    show({ ...IDLE, busy: true, total: images.length, notes });
    onBusy(true);
    while (mine.queue.length && !signal.aborted) {
      const file = mine.queue[0];
      const note = (message: string) => show({ notes: [...view.notes, { name: nameOf(file), message }] });
      show({ at: images.length - mine.queue.length + 1 });
      try {
        const { text, warnings } = await Promise.race([read(file, signal), aborted]);
        if (signal.aborted) return;
        // 더하기 전에 답을 다 풀어 둔다. 더한 뒤에 틀리면 다시 읽을 때 글이 두 번 들어간다
        const cautions = new Set(warnings.map((item) => item.trim()).filter(Boolean));
        if (text.trim()) {
          onAdd(text);
          show({ added: view.added + 1 });
        } else {
          note('글자를 찾지 못했어요.');
        }
        cautions.forEach(note);
      } catch (error) {
        if (signal.aborted) return;
        mine.failed.push(file);
        note(reasonOf(error));
      }
      mine.queue.shift();
    }
    if (signal.aborted) return;
    run = null;
    show({ busy: false, left: mine.failed });
    onBusy(false);
  }

  function stop() {
    if (!run) return;
    const { abort, queue, failed, onBusy } = run;
    run = null;
    abort.abort();
    show({ busy: false, stopped: true, left: [...failed, ...queue] });
    onBusy(false);
  }

  return { start, stop };
}

function summary({ added, stopped, left }: BatchView) {
  const said = [];
  if (stopped) said.push('읽기를 멈췄어요.');
  if (added) said.push(`이미지 ${added}장에서 읽은 글을 더했어요. 원본과 견줘 고쳐 주세요.`);
  if (left.length) said.push(`${left.length}장은 읽지 못했어요.`);
  return said.join(' ');
}

/** 공고 이미지를 골라 넣거나 끌어 놓거나 붙여 넣으면 글자를 읽어 부모에게 넘긴다. 고치기와 저장은 부모가 맡는다 */
export function PostingAttachments({ disabled = false, read, onAdd, onBusy }: PostingAttachmentsProps) {
  const uid = useId();
  const root = useRef<HTMLDivElement>(null);
  const picker = useRef<HTMLInputElement>(null);
  const [view, setView] = useState(IDLE);
  const [over, setOver] = useState(false);
  const [batch] = useState(() => createImageBatch(setView));
  const locked = disabled || view.busy;

  // 누른 단추가 사라져도 초점이 화면 맨 앞으로 튀지 않게 한다
  const holdFocus = () => {
    if (root.current?.contains(document.activeElement)) root.current.focus({ preventScroll: true });
  };
  const add = (files: File[]) => {
    if (locked || !files.length) return;
    holdFocus();
    void batch.start(files, { read, onAdd, onBusy });
  };

  useEffect(() => () => batch.stop(), [batch]);

  // 단추에 초점이 있으면 브라우저가 붙여넣기를 body 로 보내기도 해서 문서에서 듣는다.
  // 초점이 이 부품 안에 있을 때만 받으므로 다른 글 칸의 붙여넣기는 건드리지 않는다.
  useEffect(() => {
    const onPaste = (event: ClipboardEvent) => {
      if (event.defaultPrevented || !root.current?.contains(document.activeElement)) return;
      const files = Array.from(event.clipboardData?.files ?? []);
      if (!files.length) return;
      event.preventDefault();
      add(files);
    };
    document.addEventListener('paste', onPaste);
    return () => document.removeEventListener('paste', onPaste);
  });

  const onDrag = (event: DragEvent) => {
    if (!event.dataTransfer.types.includes('Files')) return;
    // 읽는 중에도 막아 두어야 브라우저가 놓은 이미지를 열며 화면을 떠나지 않는다
    event.preventDefault();
    event.stopPropagation();
    event.dataTransfer.dropEffect = locked ? 'none' : 'copy';
    setOver(!locked);
  };
  const onDrop = (event: DragEvent) => {
    setOver(false);
    if (!event.dataTransfer.types.includes('Files')) return;
    event.preventDefault();
    event.stopPropagation();
    add(Array.from(event.dataTransfer.files));
  };

  return (
    <div
      ref={root}
      className="posting-attachments"
      role="group"
      tabIndex={0}
      aria-labelledby={`${uid}-title`}
      aria-describedby={`${uid}-hint`}
      data-over={(over && !locked) || undefined}
      onDragEnter={onDrag}
      onDragOver={onDrag}
      onDragLeave={(event) => {
        if (!event.currentTarget.contains(event.relatedTarget as Node | null)) setOver(false);
      }}
      onDrop={onDrop}
    >
      <div className="pa-row">
        <ImagePlus className="pa-icon" size={22} aria-hidden="true" />
        <div className="pa-text">
          <strong id={`${uid}-title`}>공고 이미지에서 글자 읽기</strong>
          <p id={`${uid}-hint`}>
            끌어 놓거나 여기를 누르고 붙여 넣어도 돼요. PNG, JPEG, WebP를 한 장에 8MB, 한 번에 {MAX_FILES}장까지 읽어요.
            읽은 글자만 공고 글에 더하고, 더한 뒤 고칠 수 있어요.
          </p>
        </div>
        {view.busy ? (
          <button type="button" className="btn" onClick={() => { holdFocus(); batch.stop(); }}>멈추기</button>
        ) : (
          <button type="button" className="btn" disabled={disabled} onClick={() => picker.current?.click()}>이미지 고르기</button>
        )}
        <input
          ref={picker}
          type="file"
          hidden
          multiple
          accept={TYPES.join(',')}
          disabled={locked}
          aria-label="공고 이미지 고르기"
          onChange={(event) => {
            const files = Array.from(event.target.files ?? []);
            event.target.value = ''; // 같은 이미지를 다시 골라도 알아차리게 한다
            add(files);
          }}
        />
      </div>

      <div className="pa-status" role="status">
        {view.busy ? <Activity live={false} label={`이미지 ${view.total}장 중 ${view.at}번째 읽는 중`} /> : summary(view)}
      </div>
      {view.notes.length > 0 && (
        <ul className="pa-notes" aria-label="이미지마다 확인할 점">
          {view.notes.map((note, index) => <li key={index}><b>{note.name}</b> {note.message}</li>)}
        </ul>
      )}
      {!view.busy && view.left.length > 0 && (
        <button type="button" className="btn pa-retry" disabled={disabled} onClick={() => add(view.left)}>
          <RotateCcw size={15} aria-hidden="true" /> {view.left.length}장 다시 읽기
        </button>
      )}
    </div>
  );
}
