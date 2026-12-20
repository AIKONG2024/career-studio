import React from 'react';
import { ArrowRight, Building2, CheckCircle2, FileText, Layers, Settings, Sparkles } from 'lucide-react';
import type { AgentInfo } from '../types';
import './EmptyStartGuide.css';

interface Props {
  agents: AgentInfo[];
  onGoSources: () => void;
  onGoTargets: () => void;
  onGoWrite: () => void;
  onOpenSettings: () => void;
  onDismiss: () => void;
}

export const EmptyStartGuide: React.FC<Props> = ({
  agents,
  onGoSources,
  onGoTargets,
  onGoWrite,
  onOpenSettings,
  onDismiss,
}) => {
  const installedNames = agents.filter((a) => a.installed).map((a) => a.name);
  const hasAi = installedNames.length > 0;

  return (
    <div className="empty-start-wrap">
      <div className="empty-start-card" role="region" aria-labelledby="empty-start-heading">
        <header className="empty-start-head">
          <div className="empty-start-head-text">
            <span className="empty-start-eyebrow">처음이신가요?</span>
            <h1 id="empty-start-heading" className="empty-start-title">
              세 걸음으로 지원 서류를 완성할 수 있어요
            </h1>
            <p className="empty-start-sub">
              내 자료는 이 컴퓨터에만 저장되고, 바깥으로 보내기 전에 언제나 먼저 확인을 물어요.
            </p>
          </div>

          {/* AI 연결 상태 표시 자리 (다른 일꾼의 AI 연결 상태 컴포넌트를 끼워 넣을 수 있는 슬롯) */}
          <div className="empty-start-ai-slot" data-slot="ai-connection-status" aria-label="AI 연결 상태">
            <span className={`empty-start-ai-pill ${hasAi ? 'is-ok' : 'is-off'}`}>
              <Sparkles size={13} aria-hidden="true" />
              <span>
                {hasAi
                  ? `AI 연결 가능 (${installedNames.join(' · ')})`
                  : '연결된 AI가 아직 없어요 (AI 없이도 바로 쓸 수 있어요)'}
              </span>
            </span>
            <button type="button" className="empty-start-ai-btn" onClick={onOpenSettings}>
              <Settings size={13} aria-hidden="true" />
              <span>설정에서 AI 연결 보기</span>
            </button>
          </div>
        </header>

        <ol className="empty-start-steps" aria-label="이용 차례 세 걸음">
          <li className="empty-start-step">
            <div className="empty-start-step-top">
              <span className="empty-start-step-num">1단계</span>
              <Layers size={16} className="empty-start-step-ico" aria-hidden="true" />
              <h2 className="empty-start-step-title">경험 적기</h2>
            </div>
            <p className="empty-start-step-desc">
              내 경험·프로젝트·이력 카드를 모아 두어요. 예전 자소서나 문서를 여러 편 한 번에 가져올 수도 있어요.
            </p>
            <button type="button" className="empty-start-step-btn is-primary" onClick={onGoSources}>
              <span>경험 적으러 가기</span>
              <ArrowRight size={14} aria-hidden="true" />
            </button>
          </li>

          <li className="empty-start-step">
            <div className="empty-start-step-top">
              <span className="empty-start-step-num">2단계</span>
              <Building2 size={16} className="empty-start-step-ico" aria-hidden="true" />
              <h2 className="empty-start-step-title">지원할 곳 더하기</h2>
            </div>
            <p className="empty-start-step-desc">
              채용 공고 주소나 글을 넣어 지원할 곳을 만들어요. 마감일과 문항별 진척을 한눈에 관리할 수 있어요.
            </p>
            <button type="button" className="empty-start-step-btn" onClick={onGoTargets}>
              <span>지원할 곳 더하러 가기</span>
              <ArrowRight size={14} aria-hidden="true" />
            </button>
          </li>

          <li className="empty-start-step">
            <div className="empty-start-step-top">
              <span className="empty-start-step-num">3단계</span>
              <FileText size={16} className="empty-start-step-ico" aria-hidden="true" />
              <h2 className="empty-start-step-title">서류 쓰기</h2>
            </div>
            <p className="empty-start-step-desc">
              모은 경험으로 자소서·맞춤 이력서·포트폴리오를 써요. 지원할 곳을 하나 만든 뒤 바로 서류 쓰기 방이 열려요.
            </p>
            <button type="button" className="empty-start-step-btn" onClick={onGoWrite}>
              <span>서류 쓰기 자리 보기</span>
              <ArrowRight size={14} aria-hidden="true" />
            </button>
          </li>
        </ol>

        <dl className="empty-start-compare" aria-label="AI 없이 되는 일과 AI가 있으면 더 되는 일">
          <div className="empty-start-compare-row">
            <dt>
              <CheckCircle2 size={14} className="empty-start-cmp-ico is-ok" aria-hidden="true" />
              <span>AI 없이도 되는 일</span>
            </dt>
            <dd>
              경험 카드 정리 · 파일 보관 · 공고와 마감 관리 · 직접 글쓰기 · 다른 회사 이름 검사 · 겹침 검사 · PDF와 한 벌 저장
            </dd>
          </div>
          <div className="empty-start-compare-row">
            <dt>
              <Sparkles size={14} className="empty-start-cmp-ico is-accent" aria-hidden="true" />
              <span>AI가 있으면 더 되는 일</span>
            </dt>
            <dd>
              대화로 경험 정리 · 기업 분석 요약 · 쓰기 전 계획 짜기 · 내 경험 사실만으로 자소서·이력서·포트폴리오 초안 제안
            </dd>
          </div>
        </dl>

        <div className="empty-start-foot">
          <button type="button" className="empty-start-dismiss" onClick={onDismiss}>
            안내 닫고 바로 둘러보기
          </button>
        </div>
      </div>
    </div>
  );
};
