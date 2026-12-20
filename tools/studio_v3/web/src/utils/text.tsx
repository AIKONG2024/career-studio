import React from 'react';

/**
 * AI 스트리밍 중 답변 끝에 붙는 ```v3-... / ```json 패치 블록이나 도구 XML(<invoke>)이
 * 채팅창에 날것으로 노출되지 않도록 숨기고, 부드러운 실시간 조립 진행 안내를 돌려준다.
 */
export function splitStreamingDraft(raw: string): { visible: string; buildingPatch: boolean } {
  if (!raw) return { visible: '', buildingPatch: false };
  const cleaned = raw.replace(/<(?:antml:)?(?:function_calls|invoke)\b[\s\S]*$/i, '');
  const hadToolXml = cleaned.length < raw.length;

  const patchStart = cleaned.search(/```[ \t]*(?:v3-[a-z-]+|json\b|\r?\n\s*\{)/i);
  if (patchStart >= 0) {
    return { visible: cleaned.slice(0, patchStart).trimEnd(), buildingPatch: true };
  }
  // 막 백틱 3개가 열리기 시작한 순간도 깜빡임 없이 가린다
  const partialFence = cleaned.search(/```[ \t]*(?:v3-[a-z-]*|j(?:s(?:o(?:n)?)?)?)?$/i);
  if (partialFence >= 0 && cleaned.length - partialFence < 28) {
    return { visible: cleaned.slice(0, partialFence).trimEnd(), buildingPatch: true };
  }
  return { visible: cleaned.trimEnd(), buildingPatch: hadToolXml };
}

/**
 * AI 채팅 메시지의 **굵게** 표시와 줄바꿈을 안전하고 깔끔하게 렌더링한다.
 * 파싱되지 못하고 남은 v3-* 블록이 있으면 말없이 지우지 않고 접어서 볼 수 있게 둔다.
 */
export const RichChatText: React.FC<{ text: string; hideBrokenFenceFallback?: boolean }> = ({
  text,
  hideBrokenFenceFallback = false,
}) => {
  const withoutTools = (text || '').replace(/<((?:antml:)?(?:function_calls|invoke))\b[\s\S]*?(?:<\/\1>|$)/gi, '');
  const brokenMatch = withoutTools.match(/```[ \t]*v3-[a-z-]+[\s\S]*?(?:```|$)/i);
  const safe = withoutTools
    .replace(/```[ \t]*v3-[a-z-]+[\s\S]*?(?:```|$)/gi, '')
    .trim();
  const lines = safe ? safe.split('\n') : [];
  return (
    <div style={{ display: 'flex', flexDirection: 'column', gap: 4 }}>
      {lines.map((line, li) => {
        if (!line.trim()) return <div key={li} style={{ height: 4 }} />;
        const parts = line.split(/(\*\*[^*]+\*\*)/g);
        return (
          <div key={li}>
            {parts.map((part, pi) => {
              if (part.startsWith('**') && part.endsWith('**') && part.length > 4) {
                return <strong key={pi}>{part.slice(2, -2)}</strong>;
              }
              return <React.Fragment key={pi}>{part}</React.Fragment>;
            })}
          </div>
        );
      })}
      {brokenMatch && !hideBrokenFenceFallback && (
        <details
          style={{
            marginTop: 4,
            padding: '6px 8px',
            borderRadius: 6,
            border: '1px solid var(--bad, #c62828)',
            background: 'var(--bad-soft, rgba(198, 40, 40, 0.06))',
            fontSize: 12,
          }}
        >
          <summary style={{ cursor: 'pointer', fontWeight: 700, color: 'var(--bad, #c62828)' }}>
            초안의 모양이 깨져서 카드로 만들지 못했어요 · 받은 글 보기
          </summary>
          <pre
            style={{
              margin: '6px 0 0',
              whiteSpace: 'pre-wrap',
              wordBreak: 'break-word',
              fontSize: 11.5,
              maxHeight: 200,
              overflowY: 'auto',
            }}
          >
            {brokenMatch[0]}
          </pre>
        </details>
      )}
    </div>
  );
};

/**
 * WKWebView / HTTP 로컬 환경에서도 안전하게 클립보드로 복사한다.
 */
export async function copyToClipboard(text: string): Promise<boolean> {
  try {
    if (navigator.clipboard?.writeText) {
      await navigator.clipboard.writeText(text);
      return true;
    }
  } catch {
    // fallback below
  }
  try {
    const ta = document.createElement('textarea');
    ta.value = text;
    ta.style.position = 'fixed';
    ta.style.left = '-9999px';
    document.body.appendChild(ta);
    ta.focus();
    ta.select();
    const ok = document.execCommand('copy');
    ta.remove();
    return ok;
  } catch {
    return false;
  }
}
