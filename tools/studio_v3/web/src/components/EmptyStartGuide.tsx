import React from 'react';
import {
  ArrowRight,
  FolderCheck,
  Paperclip,
  PenLine,
  RotateCcw,
  Settings2,
  Sparkles,
} from 'lucide-react';
import type { AgentInfo } from '../types';
import './EmptyStartGuide.css';

export interface EmptyStartGuideProps {
  agents: AgentInfo[];
  onGoSources: () => void;
  onImportFiles: (files: File[]) => void;
  onGoTargets: () => void;
  onOpenSettings: () => void;
  onOpenRestore: () => void;
  onDismiss: () => void;
  onGoHome?: () => void;
}

const IMPORT_ACCEPT = '.pdf,.pptx,.docx,.txt,.md,.markdown,.hwp,.hwpx,.doc,.ppt';

interface QuickStep {
  num: string;
  tone: 'ink' | 'accent' | 'ok';
  Icon: typeof PenLine;
  title: string;
  desc: string;
  actionLabel?: string;
  actionKind?: 'sources' | 'targets';
}

const QUICK_STEPS: readonly QuickStep[] = [
  {
    num: '01',
    tone: 'ink',
    Icon: PenLine,
    title: '새 글에서 바로 시작',
    desc: '새 글에서 서류를 고르고 내 경험을 적거나 최근 경험을 눌러 넣으세요. 옆 참고 글이나 참고 서재의 구성 예시를 붙여 시작할 수도 있어요.',
    actionLabel: '내 경험 열기',
    actionKind: 'sources',
  },
  {
    num: '02',
    tone: 'accent',
    Icon: Sparkles,
    title: '확인 후 보내고 카드로 검토',
    desc: '고른 자소서 참고 답변 원문 한 편은 확인 후 AI로 나가며, 전송 전 선택을 뺄 수 있어요. AI 결과는 자동으로 본문에 들어가지 않고 별도 카드에서 받기·고쳐서 받기·버리기로 직접 골라요.',
  },
  {
    num: '03',
    tone: 'ok',
    Icon: FolderCheck,
    title: '작성실에서 다듬고 제출 준비',
    desc: '지원서 작성실에서 글을 다듬고 제출 준비에서 다른 회사 이름과 숫자를 확인하세요. 개인 정보를 가린 PDF·Word·문항별 복사로 채용 사이트에 직접 제출해요.',
    actionLabel: '지원서 열기',
    actionKind: 'targets',
  },
];

export const EmptyStartGuide: React.FC<EmptyStartGuideProps> = ({
  agents,
  onGoSources,
  onImportFiles,
  onGoTargets,
  onOpenSettings,
  onOpenRestore,
  onDismiss,
  onGoHome,
}) => {
  const installedNames = agents
    .filter((a) => a.installed)
    .map((a) => a.name.trim())
    .filter(Boolean);
  const hasAi = installedNames.length > 0;
  const fileRef = React.useRef<HTMLInputElement>(null);
  const handleStartHome = onGoHome ?? onDismiss;

  return (
    <div className="empty-start-guide">
      <section className="esg-shell" aria-labelledby="empty-start-heading">
        <header className="esg-hero">
          <div className="esg-hero-copy">
            <h1 id="empty-start-heading" className="esg-title">
              새 글에서 바로 시작해요
            </h1>
            <p className="esg-lead">
              문항과 내 경험만 적으면 초안 검토부터 제출까지 한 흐름으로 이어져요. 글은 이 컴퓨터에만 저장돼요.
            </p>
          </div>

          <div className="esg-actions">
            <button type="button" className="esg-btn is-primary" onClick={handleStartHome}>
              <span>새 글 쓰기</span>
              <ArrowRight size={17} aria-hidden="true" />
            </button>
            <button
              type="button"
              className="esg-btn"
              onClick={() => fileRef.current?.click()}
            >
              <Paperclip size={16} aria-hidden="true" />
              <span>예전 문서 올리기</span>
            </button>
            <input
              ref={fileRef}
              type="file"
              multiple
              hidden
              aria-label="예전 자소서와 이력서 파일 선택"
              accept={IMPORT_ACCEPT}
              onChange={(e) => {
                const files = Array.from(e.target.files || []);
                e.target.value = '';
                if (files.length > 0) onImportFiles(files);
              }}
            />
          </div>
        </header>

        <ol className="esg-board" aria-label="처음 사용 순서">
          {QUICK_STEPS.map((step) => {
            const StepIcon = step.Icon;
            const onAction =
              step.actionKind === 'sources'
                ? onGoSources
                : step.actionKind === 'targets'
                  ? onGoTargets
                  : undefined;

            return (
              <li key={step.num} className={`esg-step is-${step.tone}`}>
                <div className="esg-step-mark">
                  <span className="esg-step-ico" aria-hidden="true">
                    <StepIcon size={17} />
                  </span>
                  <span className="esg-step-num" aria-hidden="true">
                    {step.num}
                  </span>
                </div>
                <h2 className="esg-step-title">{step.title}</h2>
                <p className="esg-step-desc">{step.desc}</p>
                {step.actionLabel && onAction && (
                  <button type="button" className="esg-step-link" onClick={onAction}>
                    <span>{step.actionLabel}</span>
                    <ArrowRight size={15} aria-hidden="true" />
                  </button>
                )}
              </li>
            );
          })}
        </ol>

        <footer className="esg-foot">
          <div className="esg-status">
            <span className={`esg-status-dot${hasAi ? ' is-on' : ''}`} aria-hidden="true" />
            <span className="esg-status-text">
              {hasAi
                ? `연결된 AI: ${installedNames.join(' · ')}`
                : 'AI 없이도 직접 쓰고 제출할 수 있어요.'}
            </span>
            <button type="button" className="esg-quiet-btn" onClick={onOpenSettings}>
              <Settings2 size={14} aria-hidden="true" />
              <span>AI 설정</span>
            </button>
          </div>

          <div className="esg-foot-actions">
            <button type="button" className="esg-quiet-btn" onClick={onOpenRestore}>
              <RotateCcw size={14} aria-hidden="true" />
              <span>다른 컴퓨터 자료 복원</span>
            </button>
            <button type="button" className="esg-quiet-btn is-dismiss" onClick={onDismiss}>
              안내 닫기
            </button>
          </div>
        </footer>
      </section>
    </div>
  );
};
