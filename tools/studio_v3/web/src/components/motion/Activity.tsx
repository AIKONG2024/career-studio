import './Activity.css';

export interface ActivityProps {
  label: string;
  variant?: 'inline' | 'panel' | 'button' | 'icon';
  className?: string;
  live?: boolean;
  progress?: number;
}

/** 숫자는 서버나 파일 처리기가 실제 분량을 알려 줄 때만 받는다. */
export function Activity({
  label, variant = 'inline', className = '', live = variant === 'inline' || variant === 'panel', progress,
}: ActivityProps) {
  const decorative = variant === 'icon';
  const measured = Number.isFinite(progress) && !decorative;
  const percent = measured ? Math.min(100, Math.max(0, Math.round(progress!))) : undefined;
  const announce = live && !decorative;
  return (
    <span
      className={`studio-activity studio-activity--${variant} ${className}`.trim()}
      role={announce ? 'status' : undefined}
      aria-atomic={announce || undefined}
      aria-hidden={decorative || undefined}
    >
      <span className="studio-activity__lens" aria-hidden="true" />
      {!decorative && <span className="studio-activity__label">{label}</span>}
      {measured && <span className="studio-activity__amount" role="progressbar"
        aria-label={label} aria-valuemin={0} aria-valuemax={100} aria-valuenow={percent}>{percent}%</span>}
    </span>
  );
}
