import { PowerOff } from 'lucide-react';
import './ServerDownBanner.css';

export function ServerDownBanner() {
  return (
    <div className="server-down" role="alert">
      <PowerOff size={15} aria-hidden="true" />
      <span>커리어 스튜디오가 꺼져 있어요. 다시 열면 이어서 저장돼요.</span>
    </div>
  );
}
