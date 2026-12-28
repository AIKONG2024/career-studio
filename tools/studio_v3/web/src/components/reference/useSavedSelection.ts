import { useEffect, useRef, useState } from 'react';

type Ticket = { choice: string; version: string | void };

/**
 * 선택을 서버에서 저장한 뒤, 그 판을 받은 렌더에서 한 번만 이어 간다.
 * 새 선택/다른 문서/저장 충돌이 끼면 이전 부탁을 예약해 두지 않는다.
 * 두 호출부는 서류 id를 key로 써서 서류 이동 때 함께 사라진다.
 */
export function useSavedSelection(choice: string, version: string | undefined, blocked: boolean,
  proceed: () => void, mismatch: () => void, waiting = false) {
  const [ticket, setTicket] = useState<Ticket>();
  const current = useRef<Ticket>();
  useEffect(() => {
    if (!ticket || current.current !== ticket) return;
    if (waiting && !blocked && ticket.choice === choice && (!ticket.version || ticket.version === version)) return;
    current.current = undefined;
    setTicket(undefined);
    if (blocked || ticket.choice !== choice || (ticket.version && ticket.version !== version)) {
      mismatch();
      return;
    }
    proceed();
  }, [ticket, choice, version, blocked, proceed, mismatch, waiting]);

  return (saved: string, revision: string | void) => {
    current.current = { choice: saved, version: revision };
    setTicket(current.current);
  };
}
