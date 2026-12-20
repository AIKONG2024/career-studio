import { useEffect, useState } from 'react';
import { ArrowDownToLine, RefreshCw } from 'lucide-react';
import { req } from '../api';

interface Update {
  version: string;
  enabled: boolean;
  latest?: string;
  available?: boolean;
  pending?: string;
  digest?: string;
}

export function StudioUpdate() {
  const [info, setInfo] = useState<Update>();
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
  useEffect(() => {
    let cancelled = false;
    req<Update>('GET', '/updates/status')
      .then(res => { if (!cancelled) setInfo(res); })
      .catch(() => { if (!cancelled) setError('설치 정보를 읽지 못했어요.'); });
    return () => { cancelled = true; };
  }, []);

  async function run() {
    if (busy || !info?.enabled) return;
    setBusy(true);
    setError('');
    try {
      setInfo(info.available
        ? await req<Update>('POST', '/updates/install', { digest: info.digest })
        : await req<Update>('POST', '/updates/check', {}));
    } catch (e) {
      setError(e instanceof Error ? e.message : '업데이트를 확인하지 못했어요.');
      setInfo({version: info.version, enabled: true});
    } finally {
      setBusy(false);
    }
  }

  return (
    <section aria-label="프로그램 업데이트" style={{display:'grid', gap:8}}>
      <div style={{display:'flex', alignItems:'center', gap:10, flexWrap:'wrap'}}>
        <strong style={{fontSize:13}}>커리어 스튜디오 {info && 'v' + info.version}</strong>
        {info?.enabled && !info.pending && (
          <button type="button" className="btn" disabled={busy} onClick={() => void run()}>
            {info.available ? <ArrowDownToLine size={14} /> : <RefreshCw size={14} />}
            {busy ? (info.available ? '받는 중…' : '확인 중…') :
              info.available ? '업데이트 준비' : '업데이트 확인'}
          </button>
        )}
      </div>
      <div role="status" style={{fontSize:12, lineHeight:1.6, color:'var(--soft)'}}>
        {error || (info && (
          !info.enabled ? '개발용 폴더에서는 직접 빌드한 화면을 사용해요.' :
          info.pending ? 'v' + info.pending + ' 준비 완료. 작업을 저장한 뒤 ‘커리어 스튜디오 끄기’로 끄고 같은 폴더에서 다시 열어 주세요.' :
          info.available ? 'v' + info.latest + '을 받을 수 있어요. 개인 자료와 문체 예시는 그대로 유지돼요.' :
          info.latest ? '현재 최신 버전이에요.' :
          '버튼을 누르면 Aside에서 GitHub에 접속해요. 저장소에 접근할 수 있는 계정으로 로그인해 주세요. 작성한 글은 보내지 않아요.'
        ))}
      </div>
    </section>
  );
}
