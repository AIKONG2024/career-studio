import { useEffect, useId, useRef, useState, type ReactNode } from 'react';
import { BriefcaseBusiness, Building2, Check, ChevronDown, FileText, FolderCheck, Layers, LayoutPanelTop, PenLine, Plus } from 'lucide-react';
import type { SourceItem, TargetItem, V3Settings } from '../../types';
import { anyConflicted, confirmAndFlushBeforeLeave } from '../../utils/saveGuard';
import { getInitialDocTab, getReferenceCoverOpening, saveLocationPatch, type DeskTab } from '../../utils/locationMemory';
import { subscribeNavigateToRun } from '../../utils/bgRunsStore';
import { useNavApply } from '../../utils/navHistory';
import { Activity } from '../motion/Activity';
import { TargetWriteView } from '../TargetWriteView';
import { RecordRoom } from './RecordRoom';
import { SubmitRoom } from './SubmitRoom';
import { notesForTab, postingDocumentNotes, PostingDocHint } from './PostingDocNotes';
import './desk.css';

export interface DeskProps {
  shelfDraft?: import('../../utils/newDraftRequest').ShelfDraft;
  identity?: ReactNode;
  onDashboard?: () => Promise<void>;
  target: TargetItem;
  sources: SourceItem[];
  profile: V3Settings['profile'];
  agentId: string;
  onReload: (saved?: TargetItem) => Promise<void>;
  onRefreshSources: () => Promise<void>;
  onNotify: (message: string, error?: boolean) => void;
  /** 2단계에서 경험 고르기 */
  onLinkSources: () => void;
  onGoSources?: (id?:string) => void;
}
interface Props extends Omit<DeskProps, 'onLinkSources'> {
  onMatch?: () => Promise<void>;
  /** 위의 4단계 스테퍼가 바라는 탭. 있으면 단계를 옮기는 단추를 여기서 또 보이지 않는다 */
  externalTab?: DeskTab;
  onTabChange?: (tab: DeskTab) => void;
}
const documents = [
  ['cover', '자소서', PenLine], ['resume', '이력서', FileText], ['portfolio', '포트폴리오', LayoutPanelTop],
] as const;
const retainedTabs = ['career', 'project', 'submit'] as const;
const extras = [
  ['career', '경력기술서', BriefcaseBusiness], ['project', '프로젝트 정리', Layers],
] as const;

/** 자주 쓰지 않는 두 서류. 쓰는 중이면 단추가 그 이름을 보인다. */
export function ExtraDocuments({ tab, switching, choose }: { tab: DeskTab; switching: boolean; choose: (tab: DeskTab) => unknown }) {
  const [open, setOpen] = useState(false);
  const box = useRef<HTMLDivElement>(null);
  const trigger = useRef<HTMLButtonElement>(null);
  const id = useId();
  useEffect(() => {
    if (!open) return;
    const outside = (e: Event) => { if (!box.current?.contains(e.target as Node)) setOpen(false); };
    document.addEventListener('pointerdown', outside);
    document.addEventListener('focusin', outside);
    return () => {
      document.removeEventListener('pointerdown', outside);
      document.removeEventListener('focusin', outside);
    };
  }, [open]);
  const current = extras.find(([value]) => value === tab);
  const Icon = current?.[2] ?? Plus;
  return <div className="document-extra" ref={box} onKeyDown={e => {
    if (e.key !== 'Escape' || !open) return;
    e.preventDefault();
    e.stopPropagation();
    setOpen(false);
    trigger.current?.focus();
  }}>
    <button type="button" ref={trigger} className="document-extra-toggle" data-current={Boolean(current)} aria-current={current ? 'page' : undefined}
      aria-expanded={open} aria-controls={id} aria-label={current ? `추가 서류: ${current[1]}` : undefined} onClick={() => setOpen(v => !v)}>
      <Icon size={15} aria-hidden="true" /> {current?.[1] ?? '추가 서류'} <ChevronDown size={13} aria-hidden="true" />
    </button>
    {open && <div id={id} className="document-extra-menu glass glass--thick glass-materialize" role="group" aria-label="추가 서류">
      {extras.map(([value, name, ItemIcon]) => <button key={value} type="button" data-desk-tab={value} aria-current={tab === value ? 'page' : undefined}
        aria-disabled={switching} onClick={() => { if (switching) return; setOpen(false); trigger.current?.focus(); void choose(value); }}>
        <ItemIcon size={16} aria-hidden="true" /> {name}{tab === value && <Check size={15} aria-hidden="true" />}
      </button>)}
    </div>}
  </div>;
}

export function DocumentDesk({ externalTab, onTabChange, onMatch, ...props }: Props) {
  const [tab, setTab] = useState<DeskTab>(() => getReferenceCoverOpening()?.targetId === props.target.id
    ? 'cover'
    : externalTab ?? getInitialDocTab());
  const [loadingTab, setLoadingTab] = useState<DeskTab>();
  const moving = useRef(false);
  const currentTab = useRef(tab);
  currentTab.current = tab;
  // 같은 지원서 안에서는 이미 연 서류의 대화와 내려받기 요청을 이어 둔다.
  const [visited, setVisited] = useState<Set<DeskTab>>(() => new Set([tab]));
  useEffect(() => { setVisited(old => old.has(tab) ? old : new Set([...old, tab])); }, [tab]);
  const panel = useRef<HTMLElement>(null);
  const [editorVersion, remountEditor] = useState(0);
  // 자소서·이력서·포트폴리오는 한 편집기를 공유한다. 겹친 글을 저장하지 않고 떠나기로
  // 한 경우에만 다시 만든다. 정상 이동에는 되돌리기, 입력 초안, 선택한 문항을 유지한다.
  const moveAfterGuard = (next: DeskTab, leaveConflict = anyConflicted()) => {
    if (tab !== next && leaveConflict) {
      remountEditor(n => n + 1);
      setVisited(old => {
        const remaining = new Set(old);
        remaining.delete(tab);
        return remaining;
      });
    }
    currentTab.current = next;
    setTab(next);
  };
  const { target, onReload, onNotify } = props;
  useNavApply(view => {
    if (view.space === 'targets' && view.targetId === target.id && view.targetStep === 'write') {
      moveAfterGuard(view.docTab ?? getInitialDocTab());
    }
  });
  /** 옮겼으면 참 */
  const choose = async (next: DeskTab): Promise<boolean> => {
    if (tab === next || moving.current) return tab === next;
    moving.current = true;
    const page = panel.current;
    try {
      if (!await confirmAndFlushBeforeLeave() || currentTab.current !== tab) return false;
      const leavingConflict = anyConflicted();
      // 새 자료를 읽는 사이에 입력한 글이 동의 없이 사라지지 않게 한다.
      setLoadingTab(next);
      if (page) page.inert = true;
      await onReload();
      if (page !== panel.current || currentTab.current !== tab) return false;
      if (!leavingConflict && anyConflicted()) {
        onNotify('다른 창에서 글을 저장했어요. 두 글을 확인한 뒤 이동해 주세요.', true);
        return false;
      }
      saveLocationPatch({ docTab: next });
      moveAfterGuard(next, leavingConflict);
      return true;
    } catch (e) {
      onNotify(e instanceof Error ? e.message : '지금 글을 새로 읽지 못했어요.', true);
      return false;
    } finally {
      if (page) page.inert = false;
      moving.current = false;
      setLoadingTab(undefined);
    }
  };
  useEffect(() => subscribeNavigateToRun(run => {
    if (run.target_id === target.id && run.mode === 'write') moveAfterGuard(getInitialDocTab());
  }), [target.id, tab]);
  useEffect(() => { onTabChange?.(tab); }, [tab]);
  // 처음 열 때는 지원서가 고른 탭을 쓴다. 그 뒤에 스테퍼가 바꾼 탭으로 못 옮기면 지금 탭을 다시 알린다.
  const asked = useRef(externalTab);
  useEffect(() => {
    if (externalTab === asked.current) return;
    asked.current = externalTab;
    if (externalTab && externalTab !== tab) void choose(externalTab).then(moved => { if (!moved) onTabChange?.(currentTab.current); });
  }, [externalTab]);
  // 경험을 고르는 일은 2단계가 맡는다
  const linkSources = () => { void (onMatch ?? props.onDashboard)?.(); };
  const tabName = (value: DeskTab) => [...documents, ...extras].find(([id]) => id === value)?.[1] ?? '제출 준비';
  const switching = loadingTab !== undefined;
  // 공고가 서류를 두고 적은 문장 가운데 이 탭의 서류 이름이 나오는 것만 접어 보인다. 제출 준비는 따로 다 보인다
  const tabNotes = tab === 'submit' ? [] : notesForTab(postingDocumentNotes(target), tab);
  return <div className="doc-desk">
    {!(externalTab && tab === 'submit') && <header className="document-shelf">
      {props.identity}
      <nav className="document-choices" aria-label="서류 종류 선택"
        onKeyDown={e => {
          if (!(e.target instanceof HTMLButtonElement) || !['ArrowRight','ArrowLeft','Home','End'].includes(e.key)) return;
          e.preventDefault();
          const buttons = Array.from(e.currentTarget.querySelectorAll<HTMLButtonElement>(':scope > button, .document-extra-toggle'));
          const current = buttons.indexOf(e.target);
          if (current < 0) return;
          const next = e.key === 'Home' ? 0 : e.key === 'End' ? buttons.length - 1
            : (current + (e.key === 'ArrowLeft' ? -1 : 1) + buttons.length) % buttons.length;
          buttons[next]?.focus();
        }}>
        {documents.map(([value, name, Icon]) => (
          <button key={value} type="button" data-desk-tab={value} aria-current={tab === value ? 'page' : undefined}
            aria-controls="desk-panel" aria-busy={loadingTab === value} aria-disabled={switching} onClick={() => void choose(value)}>
            <Icon size={15} aria-hidden="true" /> {name}
          </button>
        ))}
        <ExtraDocuments tab={tab} switching={switching} choose={choose} />
      </nav>
      {!externalTab && <div className="document-actions">
        {props.onDashboard && <button type="button" aria-label="기업 분석" title="기업 분석"
          disabled={switching} onClick={() => void props.onDashboard?.()}>
          <Building2 size={16} aria-hidden="true"/><span>기업 분석</span>
        </button>}
        <button type="button" className="document-export" data-desk-tab="submit"
          aria-current={tab === 'submit' ? 'page' : undefined} aria-busy={loadingTab === 'submit'} disabled={switching} onClick={() => void choose('submit')}>
          <FolderCheck size={16} aria-hidden="true"/> 제출 준비
        </button>
      </div>}
    </header>}
    {!switching && <PostingDocHint key={'posting-doc:' + target.id + ':' + tab} notes={tabNotes} />}
    {loadingTab && <Activity className="desk-opening" label={tabName(loadingTab) + ' 여는 중'}/>}
    <section ref={panel} id="desk-panel" className="desk-page" aria-label={tabName(tab)} aria-busy={switching}>
      {retainedTabs.map(value => (tab === value || visited.has(value)) &&
        <div key={target.id + ':' + value} className="desk-retained" hidden={tab !== value}>
          {value === 'submit'
            ? <SubmitRoom {...props} visible={tab === value} onLinkSources={linkSources} choose={async next => { await choose(next); }} />
            : <RecordRoom {...props} visible={tab === value} onLinkSources={linkSources} kind={value} />}
        </div>
      )}
      {tab !== 'career' && tab !== 'project' && tab !== 'submit' && <TargetWriteView key={target.id + ':' + editorVersion} {...props} onLinkSources={linkSources}
        onGoResearch={() => void props.onDashboard?.()} docTab={tab} setDocTab={setTab} />}
    </section>
  </div>;
}
