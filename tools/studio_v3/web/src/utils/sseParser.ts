/**
 * SSE(Server-Sent Events) 프레임 파서.
 * - 청크 경계에 걸친 \r\n, 단독 \r, \n 줄바꿈을 모두 안전하게 처리한다.
 * - 주석 줄(: keepalive)은 건너뛰고, 여러 줄 data: 는 SSE 규격대로 \n 으로 이어 붙인다.
 * - 스트림 종료(EOF) 시 flush() 로 마지막 \n\n 없이 끝난 완전한 프레임도 복구한다.
 */
export interface SseFrame {
  event: string;
  data: string;
}

function parseBlock(block: string): SseFrame | null {
  if (!block) return null;
  let event = 'message';
  const dataLines: string[] = [];
  for (const line of block.split('\n')) {
    if (!line || line.startsWith(':')) continue;
    if (line.startsWith('event:')) {
      const val = line.slice(6).trim();
      if (val) event = val;
    } else if (line.startsWith('data:')) {
      dataLines.push(line.startsWith('data: ') ? line.slice(6) : line.slice(5));
    }
  }
  if (!dataLines.length) return null;
  return { event, data: dataLines.join('\n') };
}

export class SseParser {
  private buf = '';
  private pendingCR = false;

  push(chunk: string): SseFrame[] {
    if (!chunk) return [];
    let text = chunk;
    if (this.pendingCR) {
      this.pendingCR = false;
      if (text.startsWith('\n')) {
        text = text.slice(1);
      }
    }
    if (text.endsWith('\r')) {
      this.pendingCR = true;
      text = text.slice(0, -1) + '\n';
    }
    text = text.replace(/\r\n/g, '\n').replace(/\r/g, '\n');
    this.buf += text;

    const frames: SseFrame[] = [];
    let idx: number;
    while ((idx = this.buf.indexOf('\n\n')) >= 0) {
      const block = this.buf.slice(0, idx);
      this.buf = this.buf.slice(idx + 2);
      const frame = parseBlock(block);
      if (frame) frames.push(frame);
    }
    return frames;
  }

  flush(): SseFrame[] {
    this.pendingCR = false;
    const rest = this.buf.trim();
    this.buf = '';
    if (!rest) return [];
    const frame = parseBlock(rest);
    return frame ? [frame] : [];
  }
}
