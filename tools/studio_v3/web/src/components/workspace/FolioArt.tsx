import { memo, useId } from 'react';

/** 책장을 넘길 때마다 달라지는 곡면을 같은 종이의 두 모서리로 그린다. */
const fans = [
  [[-80,152,114,397,250,-98,544,116], [-76,292,112,105,271,365,589,-4]],
  [[-54,88,218,-92,150,371,555,140], [-98,193,126,355,352,-20,554,60]],
  [[-12,259,211,350,266,-9,587,102], [-55,218,202,31,274,325,571,181]],
];
const palettes = [
  ['#4427cb','#785ef9','#84c4ff','#e0fdfc','#48e2ee','#2358df','#634aff'],
  ['#2453f0','#388dfa','#b8faff','#dad2ff','#fff2ee','#ffb3da','#985bfa'],
  ['#9effea','#4388ff','#3236dc','#bfaaff','#ffe1e3','#b8eafa','#f5f0ff'],
];
function curve(line:number[],back=false) {
  const [x,y,a,b,c,d,e,f] = line;
  return back ? 'L'+e+' '+f+' C'+c+' '+d+' '+a+' '+b+' '+x+' '+y : 'M'+x+' '+y+' C'+a+' '+b+' '+c+' '+d+' '+e+' '+f;
}
const ribbons=fans.map(([first,last],i)=>{
  const threads=Array.from({length:41},(_,n)=>{
    const t=n/42;
    return curve(first.map((v,k)=>+(v+(last[k]-v)*t).toFixed(2)));
  });
  return {surface:curve(first)+curve(last,true)+'Z', threads, stops:palettes[i]};
});

export const FolioArt=memo(function FolioArt({compact=false}:{compact?:boolean}) {
  const key='folio'+useId().replace(/:/g,'');
  return <svg className={'folio-aurora'+(compact?' compact':'')} viewBox="0 0 500 292" preserveAspectRatio="xMidYMid slice" focusable="false" aria-hidden="true">
    <defs>
      {ribbons.map(({stops},i)=><linearGradient id={key+i} key={i} x1="0" y1={i===1?'0':'1'} x2="1" y2={i===1?'.38':'.45'}>
        {stops.map((stopColor,j)=><stop key={j} offset={j/(stops.length-1)} stopColor={stopColor}/>)}
      </linearGradient>)}
      <radialGradient id={key+'light'}><stop stopColor="#fff"/><stop offset="1" stopColor="#c6f7ff" stopOpacity="0"/></radialGradient>
      <linearGradient id={key+'silk'} x1="0" y1="0" x2="1" y2="0">
        <stop stopColor="#d6fbff" stopOpacity=".12"/><stop offset=".24" stopColor="#fff"/><stop offset=".55" stopColor="#fff" stopOpacity=".18"/><stop offset=".83" stopColor="#fff"/><stop offset="1" stopColor="#dcfeff" stopOpacity="0"/>
      </linearGradient>
    </defs>
    {ribbons.map(({surface,threads},i)=><g key={i} className={'leaf leaf-'+i}>
      <path d={surface} fill={'url(#'+key+i+')'} opacity={i===0?'.97':'.9'}/>
      <path d={surface} fill="none" stroke="white" strokeOpacity=".78" strokeWidth=".86"/>
      <g stroke={'url(#'+key+'silk)'} fill="none">
        {threads.map((d,j)=><path key={j} d={d} opacity={.14+.33*Math.pow(Math.cos(j/14),2)} strokeWidth={j%8===0?1:.56}/>)}
      </g>
    </g>)}
    <ellipse fill={'url(#'+key+'light)'} cx="255" cy="155" rx="86" ry="48" opacity=".54"/>
    {[[100,153,4],[432,58,3],[234,133,8],[93,81,2.5],[337,107,3],[392,124,6],[370,35,2]].map(([x,y,s],i)=>
      <g key={i} transform={'translate('+x+' '+y+') scale('+s/10+')'}>
        <g className="folio-glint" style={{animationDelay:-i*.64+'s'}}>
          <circle fill={'url(#'+key+'light)'} r="27" opacity=".53"/>
          <path d="M0 -13Q0 0 11 0Q0 0 0 13Q0 0 -11 0Q0 0 0 -13Z" fill="#fff"/>
        </g>
      </g>)}
  </svg>;
});
