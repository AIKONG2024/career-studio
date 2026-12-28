/** 원문을 고칠 때 주체·부정·계획이 달라졌을 가능성. 수정된 본문과 분리해 표시한다. */
export function MeaningNotes({ notes }: { notes?: string[] }) {
  if (!notes?.length) return null;
  return <aside className="request-material-notes" aria-label="뜻이 달라졌는지 확인할 곳">
    <b>받기 전에 확인할 점</b>
    <p>처음 제안한 초안을 기준으로 살펴봤어요.</p>
    <ul>{[...new Set(notes)].map(note => <li key={note}>{note}</li>)}</ul>
  </aside>;
}
