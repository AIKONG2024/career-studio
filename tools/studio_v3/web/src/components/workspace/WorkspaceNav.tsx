import { useEffect, useId, useLayoutEffect, useMemo, useRef, useState } from 'react';
import { BookOpen, BriefcaseBusiness, CircleHelp, House, PenLine, Layers3, Moon, Search, Settings2, Sun, UserRound, X } from 'lucide-react';
import type { SourceItem, TargetBrief } from '../../types';
import type { StudioLocationState, StudioSpace } from '../../utils/locationMemory';
import { bindSegmentedDrag, bindSpecular } from '../../utils/appleGoogleMotion';
import { guidedSpot, guidedStepOf, stageLabels } from './homeDesk';

export type Jump = (where: Partial<StudioLocationState> & { space: StudioSpace; startResearch?: boolean }) => void;
export const spaceNames = {home:'홈', targets:'지원서', sources:'내 자료', style:'참고 서재'};

/** 프리즘 표시: 유리 조각 셋이 겹치며 빛을 가른다. 색은 토큰에서 와서 밝기를 따라간다. */
export function StudioSymbol({size=28}:{size?:number}) {
  const id = useId().replace(/:/g, '');
  return <svg width={size} height={size} viewBox="0 0 32 32" fill="none" aria-hidden="true" focusable="false" className="studio-mark">
    <defs>
      <linearGradient id={id+'a'} x1="4" y1="6" x2="18" y2="28" gradientUnits="userSpaceOnUse"><stop stopColor="var(--prism-1)"/><stop offset="1" stopColor="var(--prism-2)"/></linearGradient>
      <linearGradient id={id+'b'} x1="28" y1="6" x2="14" y2="28" gradientUnits="userSpaceOnUse"><stop stopColor="var(--prism-3)"/><stop offset="1" stopColor="var(--prism-2)"/></linearGradient>
      <linearGradient id={id+'c'} x1="16" y1="2.5" x2="16" y2="20" gradientUnits="userSpaceOnUse"><stop stopColor="#fff" stopOpacity=".95"/><stop offset="1" stopColor="#fff" stopOpacity=".25"/></linearGradient>
    </defs>
    <path d="M16 2.5 3.4 24.3a3.2 3.2 0 0 0 2.8 4.8H16Z" fill={`url(#${id}a)`}/>
    <path d="M16 2.5l12.6 21.8a3.2 3.2 0 0 1-2.8 4.8H16Z" fill={`url(#${id}b)`}/>
    <path d="M16 2.5l6.3 10.9L16 20.6l-6.3-7.2Z" fill={`url(#${id}c)`}/>
    <path d="M16 20.6v8.5M16 20.6l-6.3-7.2M16 20.6l6.3-7.2" stroke="#fff" strokeOpacity=".7" strokeWidth=".9" strokeLinecap="round"/>
  </svg>;
}

/** 올리거나 누른 자리를 --x, --y 로 넘겨 .glass--press 의 빛이 손끝을 따라오게 한다. */
function usePressLight() {
  useEffect(()=>{
    const light = (e:PointerEvent)=>{
      const el = e.target instanceof Element ? e.target.closest<HTMLElement>('.glass--press') : null;
      if (!el) return;
      const box = el.getBoundingClientRect();
      if (!box.width || !box.height) return;
      el.style.setProperty('--x', `${(e.clientX - box.left) / box.width * 100}%`);
      el.style.setProperty('--y', `${(e.clientY - box.top) / box.height * 100}%`);
    };
    document.addEventListener('pointerdown', light, {passive:true});
    document.addEventListener('pointermove', light, {passive:true});
    return ()=>{
      document.removeEventListener('pointerdown', light);
      document.removeEventListener('pointermove', light);
    };
  },[]);
}

/** 글이 상단 바로 밑까지 올라왔을 때만 바에 서리를 켠다. 스크롤하는 상자가 방마다 달라 바에 닿은 상자를 찾아서 본다. */
function useScrollFrost(header:React.RefObject<HTMLElement>, space:StudioSpace) {
  useEffect(()=>{
    const bar = header.current;
    if (!bar) return;
    let pane:HTMLElement|null = null;
    const check = ()=>{ bar.toggleAttribute('data-scrolled', !!pane?.isConnected && pane.scrollTop > 4); };
    // 상자가 사라지면 scroll 이 오지 않는다. 크기가 0이 되는 것으로 알아챈다.
    const watch = typeof ResizeObserver === 'function' ? new ResizeObserver(check) : null;
    const scrolled = (e:Event)=>{
      const box = e.target;
      if (!(box instanceof HTMLElement) || !box.closest('.v3-main')) return;
      if (box !== pane) {
        if (Math.abs(box.getBoundingClientRect().top - bar.getBoundingClientRect().bottom) > 2) return;
        watch?.disconnect();
        pane = box;
        watch?.observe(box);
      }
      check();
    };
    document.addEventListener('scroll', scrolled, {capture:true, passive:true});
    return ()=>{
      document.removeEventListener('scroll', scrolled, true);
      watch?.disconnect();
      bar.removeAttribute('data-scrolled');
    };
  },[header, space]);
}

type Props = {
  space: StudioSpace; sources: SourceItem[]; targets: TargetBrief[]; name: string;
  navigate: (space:StudioSpace) => void | Promise<void>; jump: Jump; search: () => void;
  settings: () => void; help: () => void;
};

const links = [
  {key:'home', Icon:House}, {key:'targets', Icon:BriefcaseBusiness},
  {key:'sources', Icon:Layers3}, {key:'style', Icon:BookOpen},
] as const;

type HeaderProps = Pick<Props,'space'|'name'|'navigate'|'search'|'settings'|'help'> & {
  practice:boolean; dark:boolean; toggleTheme:()=>void;
  agent:string; connected:boolean; actions:React.ReactNode; children:React.ReactNode;
};

export function WorkspaceNav({space,name,navigate,settings,help,search,practice,dark,toggleTheme,
                              agent,connected,actions,children}:HeaderProps) {
  const [open, setOpen] = useState(false);
  const menuId = useId();
  const holder = useRef<HTMLDivElement>(null);
  const trigger = useRef<HTMLButtonElement>(null);
  const header = useRef<HTMLElement>(null);
  const track = useRef<HTMLDivElement>(null);
  const [turned, setTurned] = useState(false); // 처음 뜰 때는 해와 달이 돌지 않는다
  const index = links.findIndex(link=>link.key===space);
  const [firstIndex] = useState(index); // 그 뒤의 자리는 스프링이 --position 에 직접 넣는다
  const now = useRef({index, navigate});
  now.current = {index, navigate};
  const pill = useRef<ReturnType<typeof bindSegmentedDrag>>();
  usePressLight();
  useScrollFrost(header, space);
  useLayoutEffect(()=>{
    const el = track.current!;
    const bound = pill.current = bindSegmentedDrag(el, links.length, ()=>now.current.index, i=>now.current.navigate(links[i].key));
    const unbindLight = bindSpecular(el);
    return ()=>{bound.destroy();unbindLight();};
  },[]);
  useLayoutEffect(()=>{pill.current?.sync(index);},[index]);
  useEffect(()=>{
    if (!open) return;
    const outside = (e:Event)=>{
      if (holder.current && !holder.current.contains(e.target as Node) &&
          !holder.current.querySelector('[aria-modal="true"]')) setOpen(false);
    };
    const escape = (e:KeyboardEvent)=>{
      if (e.key !== 'Escape' || document.querySelector('dialog[open], [aria-modal="true"]')) return;
      e.preventDefault();
      setOpen(false);
      trigger.current?.focus();
    };
    document.addEventListener('pointerdown',outside);
    document.addEventListener('focusin',outside);
    document.addEventListener('keydown',escape);
    return ()=>{
      document.removeEventListener('pointerdown',outside);
      document.removeEventListener('focusin',outside);
      document.removeEventListener('keydown',escape);
    };
  },[open]);
  const leave = (action:()=>void)=>{setOpen(false);trigger.current?.focus();action();};
  return <header className="studio-horizon" ref={header}>
    <div className="horizon-logo">
      <button type="button" onClick={()=>void navigate('home')} aria-label="커리어 스튜디오 홈">
        <StudioSymbol/><span>커리어 스튜디오</span>
      </button>
      {practice && <small title="실제 지원서와 따로 저장해요">연습</small>}
    </div>
    <nav aria-label="작업 공간 전환" className="studio-navigation">
      <div className="nav-track" ref={track} style={{'--position':firstIndex} as React.CSSProperties}>
        <i className="nav-sheen specular" aria-hidden="true"/>
        <i className="nav-thumb" aria-hidden="true"/>
        {links.map(({key, Icon})=><button key={key} type="button" className="nav-link"
          aria-current={space===key ? 'page' : undefined} onClick={()=>void navigate(key)}>
          <Icon size={17} aria-hidden="true"/><span>{spaceNames[key]}</span>
        </button>)}
      </div>
    </nav>
    <div className="horizon-tools">
      {actions}
      <button className="horizon-search glass glass--press" type="button" onClick={search} aria-label="빠른 찾기" title="경험과 지원서 찾기">
        <Search size={18}/><kbd>{/Mac/.test(navigator.platform) ? '⌘' : 'Ctrl '}K</kbd>
      </button>
      <button className="horizon-theme glass glass--press" type="button" onClick={()=>{setTurned(true);toggleTheme();}} title={dark?'밝게':'어둡게'} aria-label={dark?'밝게':'어둡게'}>
        <span key={dark?'sun':'moon'} className="theme-mark" data-turned={turned || undefined}>{dark?<Sun size={19}/>:<Moon size={18}/>}</span>
      </button>
      <div className="horizon-account" ref={holder}>
        <button type="button" ref={trigger} aria-expanded={open} aria-controls={menuId}
          aria-label="설정과 도구" title="설정과 도구" onClick={()=>setOpen(v=>!v)}>
          {name.trim()?Array.from(name.trim())[0]:<UserRound size={18} aria-hidden="true"/>}
          <i aria-hidden="true" className={connected?'connected':''}/>
        </button>
        <div className="horizon-menu glass glass--thick glass-materialize" id={menuId} hidden={!open}>
          <button type="button" className="account-line" onClick={()=>leave(settings)} aria-label="설정 열기">
            <span><b>{name.trim() || '내 프로필'}</b><small>{connected? agent+' 연결됨':'AI 연결 설정'}</small></span>
            <Settings2 size={18}/>
          </button>
          <button type="button" onClick={()=>leave(help)}><CircleHelp size={16}/>사용 안내</button>
          {children}
        </div>
      </div>
    </div>
  </header>;
}

export function WorkspaceSearch({
  sources,
  targets,
  jump,
  close,
  dark,
  toggleTheme,
  openSettings,
}: Pick<Props, 'sources' | 'targets' | 'jump'> & {
  close: () => void;
  dark?: boolean;
  toggleTheme?: () => void;
  openSettings?: () => void;
}) {
  const ref = useRef<HTMLDialogElement>(null);
  const [query, setQuery] = useState('');
  const [active, setActive] = useState(0);
  const [typed, setTyped] = useState(false); // 차례로 내려앉는 것은 처음 열 때만. 치는 동안에는 바로 바뀐다
  const results = useMemo(() => {
    const norm = (v: string) => v.toLowerCase().normalize('NFC').replace(/\s+/g, '');
    const q = norm(query);
    const commands = [
      {
        key: 'cmd:home',
        name: '새 지원서 시작',
        note: '1단계 기업조사부터 안내해요',
        time: '9',
        group: '실행',
        icon: 'pen' as const,
        haystack: ['홈', '새 글', '자소서', '작성', '시작', '공고', '기업조사', 'new', 'write'],
        go: () => jump({ space: 'home' }),
      },
      {
        key: 'cmd:style',
        name: '합격 스타일 서재 열기',
        note: '합격 글 원문과 문장 호흡을 비교해요',
        time: '8',
        group: '실행',
        icon: 'book' as const,
        haystack: ['합격 스타일', '서재', '참고 글', 'style', 'library'],
        go: () => jump({ space: 'style' }),
      },
      {
        key: 'cmd:sources',
        name: '내 자료 정리하기',
        note: `저장된 기록 ${sources.length}건 살펴보기`,
        time: '7',
        group: '실행',
        icon: 'layers' as const,
        haystack: ['내 자료', '내 경험', '경험 추가', '이력', '프로젝트', 'experience'],
        go: () => jump({ space: 'sources', sourceId: null }),
      },
      ...(toggleTheme
        ? [
            {
              key: 'cmd:theme',
              name: dark ? '밝은 화면으로 전환' : '어두운 화면으로 전환',
              note: '눈의 피로에 맞게 화면 밝기를 바꿔요',
              time: '6',
              group: '실행',
              icon: 'theme' as const,
              haystack: ['테마', '다크', '라이트', '밝게', '어둡게', 'theme', 'dark', 'light'],
              go: () => toggleTheme(),
            },
          ]
        : []),
      ...(openSettings
        ? [
            {
              key: 'cmd:settings',
              name: '스튜디오 설정 열기',
              note: 'AI 모델 · 백업 · 글자 크기를 조정해요',
              time: '5',
              group: '실행',
              icon: 'settings' as const,
              haystack: ['설정', '모델', '백업', 'settings', 'ai'],
              go: () => openSettings(),
            },
          ]
        : []),
    ];
    const entries = [
      ...targets.map((t) => ({
        key: 't' + t.id,
        name: t.company || '새 지원서',
        note: [t.role || '지원할 곳', stageLabels[guidedStepOf(t)], t.deadline ? `마감 ${t.deadline}` : ''].filter(Boolean).join(' · '),
        time: t.updated_at,
        group: '지원서',
        icon: 'target' as const,
        haystack: [t.company, t.role, t.job_group, t.deadline],
        go: () => jump(guidedSpot(t)),
      })),
      ...sources.map((s) => ({
        key: 's' + s.id,
        name: s.title || '제목 없는 경험',
        note: s.org || s.blocks.summary || s.period || '내 경험',
        time: s.updated_at,
        group: '경험',
        icon: 'layers' as const,
        haystack: [s.title, s.org, ...s.tags, ...Object.values(s.blocks)],
        go: () => jump({ space: 'sources', sourceId: s.id }),
      })),
    ];
    if (!q) {
      return [...commands.slice(0, 4), ...entries.sort((a, b) => b.time.localeCompare(a.time)).slice(0, 12)];
    }
    const matchedCmds = commands.filter((x) => norm(x.haystack.join(' ') + ' ' + x.name).includes(q));
    const matchedItems = entries
      .filter((x) => norm(x.haystack.join(' ')).includes(q))
      .sort((a, b) => Number(norm(b.name).includes(q)) - Number(norm(a.name).includes(q)) || b.time.localeCompare(a.time));
    return [...matchedCmds, ...matchedItems].slice(0, 48);
  }, [sources, targets, query, jump, dark, toggleTheme, openSettings]);
  useEffect(() => {
    const dialog = ref.current!;
    dialog.showModal();
    return () => dialog.close();
  }, []);
  useEffect(() => {
    document.getElementById('find-r' + active)?.scrollIntoView({ block: 'nearest' });
  }, [active]);
  const open = (index: number) => {
    if (results[index]) {
      close();
      results[index].go();
    }
  };
  const renderIcon = (kind: (typeof results)[number]['icon']) => {
    if (kind === 'pen') return <PenLine size={16} aria-hidden="true" />;
    if (kind === 'book') return <BookOpen size={16} aria-hidden="true" />;
    if (kind === 'theme') return dark ? <Sun size={16} aria-hidden="true" /> : <Moon size={16} aria-hidden="true" />;
    if (kind === 'settings') return <Settings2 size={16} aria-hidden="true" />;
    if (kind === 'target') return <BriefcaseBusiness size={16} aria-hidden="true" />;
    return <Layers3 size={16} aria-hidden="true" />;
  };
  return (
    <dialog
      className="quick-find glass-materialize"
      aria-label="빠른 찾기"
      ref={ref}
      onCancel={(e) => {
        e.preventDefault();
        close();
      }}
      onClick={(e) => {
        if (e.target === e.currentTarget) close();
      }}
    >
      <div>
        <header>
          <Search size={19} aria-hidden="true" />
          <input
            autoFocus
            aria-label="경험과 지원서, 빠른 실행 검색"
            placeholder="명령, 지원서, 경험 검색…"
            value={query}
            role="combobox"
            aria-expanded={true}
            aria-controls="find-results"
            aria-autocomplete="list"
            aria-activedescendant={results.length ? 'find-r' + active : undefined}
            onChange={(e) => {
              setQuery(e.target.value);
              setTyped(true);
              setActive(0);
            }}
            onKeyDown={(e) => {
              if (e.nativeEvent.isComposing || !results.length) return;
              if (e.key === 'ArrowDown' || e.key === 'ArrowUp') {
                e.preventDefault();
                setActive((i) => (i + (e.key === 'ArrowDown' ? 1 : -1) + results.length) % results.length);
              }
              if (e.key === 'Enter') {
                e.preventDefault();
                open(active);
              }
            }}
          />
          <kbd className="qf-esc" aria-hidden="true">Esc</kbd>
          <button onClick={close} aria-label="검색 닫기">
            <X size={18} />
          </button>
        </header>
        <div className="find-label">{query ? `검색 결과 ${results.length}건` : '빠른 실행 · 최근 항목'}</div>
        <div id="find-results" className={`scroll-edge${typed ? '' : ' tab-enter'}`} role="listbox" aria-label="찾은 경험과 지원서">
          {results.map((r, i) => (
            <button
              key={r.key}
              type="button"
              id={'find-r' + i}
              role="option"
              aria-selected={i === active}
              tabIndex={-1}
              onMouseMove={() => setActive(i)}
              onClick={() => open(i)}
            >
              {renderIcon(r.icon)}
              <span>
                <b>{r.name}</b>
                <small>{r.note}</small>
              </span>
              <em>{r.group}</em>
            </button>
          ))}
        </div>
        {!results.length && (
          <p>{query ? '일치하는 항목이 없어요. 짧은 단어로 다시 찾아보세요.' : '작성한 경험과 지원서가 여기에 표시돼요.'}</p>
        )}
        <footer>
          <span><kbd>↑</kbd><kbd>↓</kbd> 이동</span>
          <span><kbd>↵</kbd> 열기</span>
          <span><kbd>Esc</kbd> 닫기</span>
        </footer>
      </div>
    </dialog>
  );
}
