import React, { useEffect, useId, useRef, useState } from 'react';
import './InkField.css';

export interface InkFieldProps {
  className?: string;
  still?: boolean;
}

interface RGB {
  r: number;
  g: number;
  b: number;
}

interface ThemePalette {
  isDark: boolean;
  deepCobalt: RGB;
  cobalt: RGB;
  indigo: RGB;
  violet: RGB;
  pink: RGB;
  roseMist: RGB;
  mint: RGB;
  sky: RGB;
  glint: RGB;
}

interface RibbonSpec {
  ampX: number;
  bendX: number;
  freqX: number;
  phaseX: number;
  hX: number;
  archY: number;
  dirY: number;
  waveY1: number;
  freqY1: number;
  phaseY1: number;
  hY1: number;
  waveY2: number;
  freqY2: number;
  phaseY2: number;
  hY2: number;
  waveZ1: number;
  freqZ1: number;
  phaseZ1: number;
  hZ1: number;
  waveZ2: number;
  freqZ2: number;
  phaseZ2: number;
  hZ2: number;
  baseWidth: number;
  twistBase: number;
  twistTurns: number;
  twistWave: number;
  phaseTwist: number;
  hTwist: number;
  phaseW: number;
  hW: number;
  flutterAmp: number;
  hFlutter: number;
  strandWeight: number;
  veilWeight: number;
  paletteShift: number;
}

interface StrandSeed {
  ribbon: number;
  band: number;
  v: number;
  phase: number;
  freq: number;
  flutterScale: number;
  ampBias: number;
}

interface DustSeed {
  ribbon: number;
  u0: number;
  speedMul: number;
  vSpread: number;
  zSpread: number;
  yJitter: number;
  radius: number;
  kind: 0 | 1 | 2; // 0: micro dust, 1: soft mote, 2: 4-point star glint
  twinkleFreq: number;
  twinklePhase: number;
  colorIndex: number;
}

interface RibbonBuffers {
  sx: Float32Array;
  sy: Float32Array;
  sz: Float32Array;
  wx: Float32Array;
  wy: Float32Array;
  wz: Float32Array;
  halfW: Float32Array;
  fold: Float32Array;
  taper: Float32Array;
  meanZ: number;
}

interface QuadEntry {
  ribbon: number;
  seg: number;
  z: number;
}

interface MaskCache {
  w: number;
  h: number;
  hGrad: CanvasGradient | null;
  vGrad: CanvasGradient | null;
}

const TAU = Math.PI * 2;
const LOOP_SECONDS = 22;
const STILL_PHASE = 1.18;
const FOV = 3.55;
const MAX_SEGMENTS = 44;
const BAND_COUNT = 6;

const LIGHT_PALETTE: ThemePalette = {
  isDark: false,
  deepCobalt: { r: 38, g: 53, b: 122 },
  cobalt: { r: 47, g: 91, b: 234 },
  indigo: { r: 91, g: 92, b: 230 },
  violet: { r: 139, g: 123, b: 242 },
  pink: { r: 232, g: 87, b: 143 },
  roseMist: { r: 255, g: 196, b: 214 },
  mint: { r: 18, g: 168, b: 216 },
  sky: { r: 95, g: 184, b: 238 },
  glint: { r: 255, g: 255, b: 255 },
};

const DARK_PALETTE: ThemePalette = {
  isDark: true,
  deepCobalt: { r: 91, g: 108, b: 200 },
  cobalt: { r: 143, g: 168, b: 255 },
  indigo: { r: 143, g: 162, b: 255 },
  violet: { r: 180, g: 166, b: 255 },
  pink: { r: 255, g: 158, b: 192 },
  roseMist: { r: 255, g: 217, b: 230 },
  mint: { r: 99, g: 216, b: 247 },
  sky: { r: 168, g: 220, b: 255 },
  glint: { r: 255, g: 255, b: 255 },
};

// 5개의 3차원 비단 띠: 모든 시간 고조파(h*)를 정수로 두어 LOOP_SECONDS마다 이음새 없이 순환한다.
// 상단·하단 대칭 호(archY)와 S자 파동이 가운데를 부드럽게 감싸며 좌우·전후로 교차한다.
const RIBBONS: readonly RibbonSpec[] = [
  {
    ampX: 0.92,
    bendX: 0.08,
    freqX: 1.0,
    phaseX: 0.3,
    hX: 1,
    archY: 0.44,
    dirY: -1,
    waveY1: 0.28,
    freqY1: 1.6,
    phaseY1: 0.15,
    hY1: 1,
    waveY2: 0.1,
    freqY2: 2.6,
    phaseY2: 1.7,
    hY2: -2,
    waveZ1: 0.48,
    freqZ1: 1.5,
    phaseZ1: 0.35,
    hZ1: 1,
    waveZ2: 0.16,
    freqZ2: 2.5,
    phaseZ2: 2.1,
    hZ2: 2,
    baseWidth: 0.34,
    twistBase: 0.42,
    twistTurns: 1.7,
    twistWave: 0.55,
    phaseTwist: 0.3,
    hTwist: 1,
    phaseW: 0.5,
    hW: 1,
    flutterAmp: 0.09,
    hFlutter: 2,
    strandWeight: 1.0,
    veilWeight: 1.0,
    paletteShift: 0,
  },
  {
    ampX: 0.92,
    bendX: 0.08,
    freqX: 1.0,
    phaseX: 3.44,
    hX: -1,
    archY: 0.44,
    dirY: 1,
    waveY1: 0.28,
    freqY1: 1.6,
    phaseY1: 3.29,
    hY1: -1,
    waveY2: 0.1,
    freqY2: 2.6,
    phaseY2: 4.84,
    hY2: 2,
    waveZ1: 0.48,
    freqZ1: 1.5,
    phaseZ1: 3.49,
    hZ1: -1,
    waveZ2: 0.16,
    freqZ2: 2.5,
    phaseZ2: 5.24,
    hZ2: -2,
    baseWidth: 0.33,
    twistBase: 1.72,
    twistTurns: -1.75,
    twistWave: 0.58,
    phaseTwist: 1.8,
    hTwist: -1,
    phaseW: 2.1,
    hW: -1,
    flutterAmp: 0.085,
    hFlutter: -2,
    strandWeight: 0.96,
    veilWeight: 0.96,
    paletteShift: 1,
  },
  {
    ampX: 0.88,
    bendX: 0.09,
    freqX: 1.2,
    phaseX: 1.2,
    hX: 1,
    archY: 0.36,
    dirY: -1,
    waveY1: 0.33,
    freqY1: 1.9,
    phaseY1: 1.9,
    hY1: 2,
    waveY2: 0.09,
    freqY2: 3.0,
    phaseY2: 2.7,
    hY2: -1,
    waveZ1: 0.44,
    freqZ1: 1.8,
    phaseZ1: 1.75,
    hZ1: 2,
    waveZ2: 0.18,
    freqZ2: 2.2,
    phaseZ2: 0.45,
    hZ2: -1,
    baseWidth: 0.26,
    twistBase: 0.92,
    twistTurns: 2.1,
    twistWave: 0.5,
    phaseTwist: 3.2,
    hTwist: 2,
    phaseW: 3.9,
    hW: 2,
    flutterAmp: 0.1,
    hFlutter: 3,
    strandWeight: 0.86,
    veilWeight: 0.84,
    paletteShift: 2,
  },
  {
    ampX: 0.86,
    bendX: 0.09,
    freqX: 1.2,
    phaseX: 4.34,
    hX: -1,
    archY: 0.36,
    dirY: 1,
    waveY1: 0.33,
    freqY1: 1.9,
    phaseY1: 5.04,
    hY1: -2,
    waveY2: 0.09,
    freqY2: 3.0,
    phaseY2: 5.84,
    hY2: 1,
    waveZ1: 0.46,
    freqZ1: 1.8,
    phaseZ1: 4.89,
    hZ1: -2,
    waveZ2: 0.18,
    freqZ2: 2.2,
    phaseZ2: 3.59,
    hZ2: 1,
    baseWidth: 0.25,
    twistBase: 2.38,
    twistTurns: 1.9,
    twistWave: 0.62,
    phaseTwist: 4.6,
    hTwist: -2,
    phaseW: 1.2,
    hW: -2,
    flutterAmp: 0.085,
    hFlutter: -3,
    strandWeight: 0.84,
    veilWeight: 0.8,
    paletteShift: 3,
  },
  {
    ampX: 0.94,
    bendX: 0.07,
    freqX: 1.0,
    phaseX: 5.05,
    hX: 1,
    archY: 0.06,
    dirY: -1,
    waveY1: 0.42,
    freqY1: 2.0,
    phaseY1: 0.55,
    hY1: 1,
    waveY2: 0.1,
    freqY2: 3.0,
    phaseY2: 3.85,
    hY2: -1,
    waveZ1: 0.4,
    freqZ1: 1.4,
    phaseZ1: 2.85,
    hZ1: 1,
    waveZ2: 0.15,
    freqZ2: 2.2,
    phaseZ2: 5.1,
    hZ2: -1,
    baseWidth: 0.28,
    twistBase: 1.22,
    twistTurns: -1.55,
    twistWave: 0.48,
    phaseTwist: 5.5,
    hTwist: 1,
    phaseW: 4.8,
    hW: 1,
    flutterAmp: 0.08,
    hFlutter: 2,
    strandWeight: 0.76,
    veilWeight: 0.76,
    paletteShift: 4,
  },
];

function createSeededRandom(seed: number): () => number {
  let state = seed >>> 0;
  return () => {
    state = (state + 0x6d2b79f5) | 0;
    let t = Math.imul(state ^ (state >>> 15), 1 | state);
    t = (t + Math.imul(t ^ (t >>> 7), 61 | t)) ^ t;
    return ((t ^ (t >>> 14)) >>> 0) / 4294967296;
  };
}

function buildStrandSeeds(): StrandSeed[] {
  const rand = createSeededRandom(20261226);
  const perRibbon = [68, 64, 58, 56, 48]; // 총 294가닥 (뷰포트·열 상태에 따라 단계 조절)
  const seeds: StrandSeed[] = [];
  for (let r = 0; r < RIBBONS.length; r += 1) {
    const count = perRibbon[r];
    for (let i = 0; i < count; i += 1) {
      const baseV = count > 1 ? (i / (count - 1)) * 2 - 1 : 0;
      const jitter = (rand() - 0.5) * (1.8 / count);
      const v = Math.max(-1, Math.min(1, baseV + jitter));
      const band = Math.min(BAND_COUNT - 1, Math.max(0, Math.floor(((v + 1) * 0.5) * BAND_COUNT)));
      seeds.push({
        ribbon: r,
        band,
        v,
        phase: rand() * TAU,
        freq: 2.1 + rand() * 1.9,
        flutterScale: 0.55 + rand() * 0.9,
        ampBias: 0.75 + rand() * 0.5,
      });
    }
  }
  return seeds;
}

function buildDustSeeds(): DustSeed[] {
  const rand = createSeededRandom(941207);
  const count = 164;
  const list: DustSeed[] = [];
  const twinkleHarmonics = [2, 3, 4, 5];
  for (let i = 0; i < count; i += 1) {
    const roll = rand();
    const kind: 0 | 1 | 2 = roll < 0.72 ? 0 : roll < 0.91 ? 1 : 2;
    const radius =
      kind === 0 ? 0.5 + rand() * 0.55 : kind === 1 ? 1.15 + rand() * 0.75 : 1.0 + rand() * 0.65;
    list.push({
      ribbon: i % RIBBONS.length,
      u0: rand(),
      speedMul: rand() < 0.68 ? 1 : 2,
      vSpread: (rand() - 0.5) * 3.1,
      zSpread: (rand() - 0.5) * 0.52,
      yJitter: (rand() - 0.5) * 0.24,
      radius,
      kind,
      twinkleFreq: twinkleHarmonics[Math.floor(rand() * twinkleHarmonics.length)],
      twinklePhase: rand() * TAU,
      colorIndex: Math.floor(rand() * 6),
    });
  }
  return list;
}

const STRAND_SEEDS: readonly StrandSeed[] = buildStrandSeeds();
const DUST_SEEDS: readonly DustSeed[] = buildDustSeeds();

function rgba(c: RGB, alpha: number): string {
  const a = alpha < 0 ? 0 : alpha > 1 ? 1 : alpha;
  return `rgba(${c.r}, ${c.g}, ${c.b}, ${a.toFixed(3)})`;
}

function mixRgb(a: RGB, b: RGB, t: number): RGB {
  const clamped = t < 0 ? 0 : t > 1 ? 1 : t;
  return {
    r: Math.round(a.r + (b.r - a.r) * clamped),
    g: Math.round(a.g + (b.g - a.g) * clamped),
    b: Math.round(a.b + (b.b - a.b) * clamped),
  };
}

function parseCssColorLuminance(raw: string | null | undefined): number | null {
  if (!raw) return null;
  const m = raw.match(/rgba?\(\s*([\d.]+)\s*,\s*([\d.]+)\s*,\s*([\d.]+)(?:\s*,\s*([\d.]+))?\s*\)/i);
  if (!m) return null;
  const alpha = m[4] !== undefined ? Number(m[4]) : 1;
  if (!Number.isFinite(alpha) || alpha < 0.25) return null;
  const r = Number(m[1]) / 255;
  const g = Number(m[2]) / 255;
  const b = Number(m[3]) / 255;
  if (!Number.isFinite(r) || !Number.isFinite(g) || !Number.isFinite(b)) return null;
  return 0.2126 * r + 0.7152 * g + 0.0722 * b;
}

function detectDarkSurface(el: HTMLElement | null): boolean {
  if (typeof document !== 'undefined' && typeof window !== 'undefined' && typeof window.getComputedStyle === 'function') {
    let cur: HTMLElement | null = el ? el.parentElement : null;
    for (let depth = 0; cur && depth < 6; depth += 1) {
      const lum = parseCssColorLuminance(window.getComputedStyle(cur).backgroundColor);
      if (lum !== null) return lum < 0.44;
      cur = cur.parentElement;
    }
  }
  if (typeof document !== 'undefined' && document.documentElement) {
    const theme = (document.documentElement.dataset.theme || '').toLowerCase();
    if (theme === 'tomoshibi' || theme === 'dark') return true;
    if (theme === 'paper' || theme === 'light') return false;
  }
  if (typeof window !== 'undefined' && typeof window.matchMedia === 'function') {
    return window.matchMedia('(prefers-color-scheme: dark)').matches;
  }
  return false;
}

function detectReducedMotion(): boolean {
  if (typeof window === 'undefined' || typeof window.matchMedia !== 'function') return false;
  return window.matchMedia('(prefers-reduced-motion: reduce)').matches;
}

function subscribeMediaQuery(mq: MediaQueryList, handler: () => void): () => void {
  if (typeof mq.addEventListener === 'function') {
    mq.addEventListener('change', handler);
    return () => mq.removeEventListener('change', handler);
  }
  if (typeof mq.addListener === 'function') {
    mq.addListener(handler);
    return () => mq.removeListener(handler);
  }
  return () => {};
}

function evalSpine3D(spec: RibbonSpec, u: number, phase: number): { x: number; y: number; z: number } {
  const s = u * 2 - 1;
  const endMask = Math.sin(Math.PI * u);
  const x =
    s * spec.ampX +
    spec.bendX * endMask * Math.sin(Math.PI * s * spec.freqX + spec.phaseX + spec.hX * phase);
  const y =
    spec.archY * Math.cos(Math.PI * 0.5 * s) * spec.dirY +
    spec.waveY1 * Math.sin(Math.PI * spec.freqY1 * u + spec.phaseY1 + spec.hY1 * phase) +
    spec.waveY2 * Math.cos(Math.PI * spec.freqY2 * u + spec.phaseY2 + spec.hY2 * phase);
  const z =
    spec.waveZ1 * Math.sin(Math.PI * spec.freqZ1 * u + spec.phaseZ1 + spec.hZ1 * phase) +
    spec.waveZ2 * Math.cos(Math.PI * spec.freqZ2 * u + spec.phaseZ2 + spec.hZ2 * phase);
  return { x, y, z };
}

function pickPaletteStops(palette: ThemePalette, shift: number, band: number): [RGB, RGB, RGB, RGB] {
  const cycle: RGB[] = [
    palette.deepCobalt,
    palette.cobalt,
    palette.indigo,
    palette.violet,
    palette.pink,
    palette.roseMist,
    palette.mint,
    palette.sky,
  ];
  const base = (shift * 2 + band) % cycle.length;
  return [
    cycle[base],
    cycle[(base + 2) % cycle.length],
    cycle[(base + 4) % cycle.length],
    cycle[(base + 6) % cycle.length],
  ];
}

function pickDustColor(palette: ThemePalette, index: number): RGB {
  switch (index % 6) {
    case 0:
      return palette.cobalt;
    case 1:
      return palette.violet;
    case 2:
      return palette.pink;
    case 3:
      return palette.mint;
    case 4:
      return palette.sky;
    default:
      return palette.isDark ? palette.glint : palette.indigo;
  }
}

function computeQualityProfile(
  width: number,
  height: number,
  thermalLevel: number,
): { segments: number; strandStride: number; dustCount: number } {
  const area = width * height;
  let segments = area > 220000 ? 44 : area > 110000 ? 36 : 30;
  let strandStride = area > 220000 ? 1 : area > 110000 ? 1 : 1.35;
  let dustCount = area > 220000 ? 164 : area > 110000 ? 136 : 104;

  if (thermalLevel === 1) {
    segments = Math.max(26, Math.round(segments * 0.8));
    strandStride *= 1.35;
    dustCount = Math.round(dustCount * 0.78);
  } else if (thermalLevel >= 2) {
    segments = Math.max(22, Math.round(segments * 0.65));
    strandStride *= 1.75;
    dustCount = Math.round(dustCount * 0.6);
  }
  return { segments: Math.min(MAX_SEGMENTS, segments), strandStride, dustCount };
}

function computeRibbonBuffers(
  buffers: RibbonBuffers[],
  width: number,
  height: number,
  phase: number,
  segments: number,
): void {
  const cx = width * 0.5;
  const cy = height * 0.5;
  const aspect = width / Math.max(1, height);
  const compactFactor = aspect < 2.0 ? 0.94 : 1.0;
  const spanX = width * (aspect < 2.0 ? 0.41 : 0.43);
  const spanY = height * (aspect < 2.0 ? 0.34 : 0.36);
  const widthUnit = Math.min(height * 0.43, width * 0.21) * compactFactor;
  const eps = 0.008;

  for (let r = 0; r < RIBBONS.length; r += 1) {
    const spec = RIBBONS[r];
    const buf = buffers[r];
    let zAccum = 0;

    for (let j = 0; j <= segments; j += 1) {
      const u = j / segments;
      const p = evalSpine3D(spec, u, phase);
      const pPrev = evalSpine3D(spec, Math.max(0, u - eps), phase);
      const pNext = evalSpine3D(spec, Math.min(1, u + eps), phase);

      let tx = pNext.x - pPrev.x;
      let ty = pNext.y - pPrev.y;
      let tz = pNext.z - pPrev.z;
      const tLen = Math.hypot(tx, ty, tz) || 1;
      tx /= tLen;
      ty /= tLen;
      tz /= tLen;

      // 기준 상향 벡터와 외적으로 부드러운 3D 리본 프레임 구성
      const refX = Math.abs(ty) > 0.92 ? 1 : 0;
      const refY = Math.abs(ty) > 0.92 ? 0 : 1;
      const refZ = 0;

      let bx = ty * refZ - tz * refY;
      let by = tz * refX - tx * refZ;
      let bz = tx * refY - ty * refX;
      const bLen = Math.hypot(bx, by, bz) || 1;
      bx /= bLen;
      by /= bLen;
      bz /= bLen;

      const nx = by * tz - bz * ty;
      const ny = bz * tx - bx * tz;
      const nz = bx * ty - by * tx;

      const twist =
        spec.twistBase +
        spec.twistTurns * Math.PI * u +
        spec.twistWave * Math.sin(TAU * u + spec.phaseTwist + spec.hTwist * phase);
      const cosT = Math.cos(twist);
      const sinT = Math.sin(twist);

      const wVecX = cosT * nx + sinT * bx;
      const wVecY = cosT * ny + sinT * by;
      const wVecZ = cosT * nz + sinT * bz;
      const normZ = -sinT * nz + cosT * bz;

      const taper = Math.pow(Math.sin(Math.PI * u), 0.92);
      const breath = 0.86 + 0.14 * Math.sin(TAU * u + spec.phaseW + spec.hW * phase);
      const scale = FOV / (FOV + p.z);

      buf.sx[j] = cx + p.x * spanX * scale;
      buf.sy[j] = cy + p.y * spanY * scale;
      buf.sz[j] = p.z;
      buf.wx[j] = wVecX;
      buf.wy[j] = wVecY;
      buf.wz[j] = wVecZ;
      buf.halfW[j] = spec.baseWidth * widthUnit * taper * breath * scale;
      buf.fold[j] = Math.pow(1 - Math.min(1, Math.abs(normZ)), 1.42);
      buf.taper[j] = taper;
      zAccum += p.z;
    }
    buf.meanZ = zAccum / (segments + 1);
  }
}

function drawSmoothPolyline(ctx: CanvasRenderingContext2D, xs: Float32Array, ys: Float32Array, count: number): void {
  if (count < 2) return;
  ctx.moveTo(xs[0], ys[0]);
  for (let j = 1; j < count - 1; j += 1) {
    const mx = (xs[j] + xs[j + 1]) * 0.5;
    const my = (ys[j] + ys[j + 1]) * 0.5;
    ctx.quadraticCurveTo(xs[j], ys[j], mx, my);
  }
  ctx.lineTo(xs[count - 1], ys[count - 1]);
}

function drawEdgeFeather(ctx: CanvasRenderingContext2D, width: number, height: number, cache: MaskCache): void {
  if (cache.w !== width || cache.h !== height || !cache.hGrad || !cache.vGrad) {
    const hGrad = ctx.createLinearGradient(0, 0, width, 0);
    hGrad.addColorStop(0, 'rgba(0, 0, 0, 0)');
    hGrad.addColorStop(0.085, 'rgba(0, 0, 0, 1)');
    hGrad.addColorStop(0.915, 'rgba(0, 0, 0, 1)');
    hGrad.addColorStop(1, 'rgba(0, 0, 0, 0)');

    const vGrad = ctx.createLinearGradient(0, 0, 0, height);
    vGrad.addColorStop(0, 'rgba(0, 0, 0, 0)');
    vGrad.addColorStop(0.125, 'rgba(0, 0, 0, 1)');
    vGrad.addColorStop(0.875, 'rgba(0, 0, 0, 1)');
    vGrad.addColorStop(1, 'rgba(0, 0, 0, 0)');

    cache.w = width;
    cache.h = height;
    cache.hGrad = hGrad;
    cache.vGrad = vGrad;
  }

  ctx.save();
  ctx.globalCompositeOperation = 'destination-in';
  ctx.fillStyle = cache.hGrad;
  ctx.fillRect(0, 0, width, height);
  ctx.fillStyle = cache.vGrad;
  ctx.fillRect(0, 0, width, height);
  ctx.restore();
}

function renderInkFrame(
  ctx: CanvasRenderingContext2D,
  buffers: RibbonBuffers[],
  quads: QuadEntry[],
  tmpX: Float32Array,
  tmpY: Float32Array,
  maskCache: MaskCache,
  width: number,
  height: number,
  dpr: number,
  phase: number,
  palette: ThemePalette,
  thermalLevel: number,
): void {
  if (width < 2 || height < 2) return;

  const { segments, strandStride, dustCount } = computeQualityProfile(width, height, thermalLevel);
  const pointCount = segments + 1;

  ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
  ctx.clearRect(0, 0, width, height);

  computeRibbonBuffers(buffers, width, height, phase, segments);

  // 1. 비단 띠 윤곽을 따르는 부드러운 굴절 광채 베일 (원형 덩어리가 아닌 실제 3D 띠 실루엣)
  const ribbonOrder = [0, 1, 2, 3, 4].sort((a, b) => buffers[b].meanZ - buffers[a].meanZ);

  ctx.save();
  ctx.globalCompositeOperation = palette.isDark ? 'lighter' : 'source-over';
  for (let idx = 0; idx < ribbonOrder.length; idx += 1) {
    const r = ribbonOrder[idx];
    const spec = RIBBONS[r];
    const buf = buffers[r];
    const [c0, c1, c2, c3] = pickPaletteStops(palette, spec.paletteShift, 1);
    const waveShift = 0.08 * Math.sin(phase + r * 1.25);

    const g = ctx.createLinearGradient(buf.sx[0], buf.sy[0], buf.sx[segments], buf.sy[segments]);
    const veilBase = (palette.isDark ? 0.095 : 0.072) * spec.veilWeight;
    g.addColorStop(0, rgba(c0, 0));
    g.addColorStop(0.18, rgba(c0, veilBase * 0.85));
    g.addColorStop(Math.max(0.24, Math.min(0.56, 0.41 + waveShift)), rgba(c1, veilBase * 1.05));
    g.addColorStop(Math.max(0.58, Math.min(0.8, 0.67 + waveShift * 0.7)), rgba(c2, veilBase * 0.98));
    g.addColorStop(0.86, rgba(c3, veilBase * 0.78));
    g.addColorStop(1, rgba(c3, 0));

    ctx.beginPath();
    for (let j = 0; j < pointCount; j += 1) {
      const hw = buf.halfW[j] * 1.52;
      const pScale = FOV / (FOV + buf.sz[j] + buf.wz[j] * 0.18);
      const x = buf.sx[j] + buf.wx[j] * hw * pScale;
      const y = buf.sy[j] + buf.wy[j] * hw * pScale;
      if (j === 0) ctx.moveTo(x, y);
      else ctx.lineTo(x, y);
    }
    for (let j = pointCount - 1; j >= 0; j -= 1) {
      const hw = buf.halfW[j] * 1.52;
      const pScale = FOV / (FOV + buf.sz[j] - buf.wz[j] * 0.18);
      ctx.lineTo(buf.sx[j] - buf.wx[j] * hw * pScale, buf.sy[j] - buf.wy[j] * hw * pScale);
    }
    ctx.closePath();
    ctx.fillStyle = g;
    ctx.fill();
  }
  ctx.restore();

  // 2. Z-정렬된 3D 반투명 오간자 비단 면 (접히는 각도마다 광학적 굴절·광택 강화)
  quads.length = 0;
  for (let r = 0; r < RIBBONS.length; r += 1) {
    const buf = buffers[r];
    for (let j = 0; j < segments; j += 1) {
      quads.push({ ribbon: r, seg: j, z: (buf.sz[j] + buf.sz[j + 1]) * 0.5 });
    }
  }
  quads.sort((a, b) => b.z - a.z);

  ctx.save();
  ctx.globalCompositeOperation = 'source-over';
  for (let q = 0; q < quads.length; q += 1) {
    const { ribbon: r, seg: j } = quads[q];
    const spec = RIBBONS[r];
    const buf = buffers[r];
    const uMid = (j + 0.5) / segments;
    const taper = (buf.taper[j] + buf.taper[j + 1]) * 0.5;
    if (taper < 0.03) continue;

    const fold = (buf.fold[j] + buf.fold[j + 1]) * 0.5;
    const [c0, c1, c2, c3] = pickPaletteStops(palette, spec.paletteShift, 2);
    const localRgb =
      uMid < 0.34
        ? mixRgb(c0, c1, uMid / 0.34)
        : uMid < 0.68
          ? mixRgb(c1, c2, (uMid - 0.34) / 0.34)
          : mixRgb(c2, c3, (uMid - 0.68) / 0.32);

    const alpha =
      (palette.isDark ? 0.082 : 0.068) *
      spec.veilWeight *
      taper *
      (0.32 + 0.95 * fold);

    const hw0 = buf.halfW[j];
    const hw1 = buf.halfW[j + 1];
    ctx.beginPath();
    ctx.moveTo(buf.sx[j] + buf.wx[j] * hw0, buf.sy[j] + buf.wy[j] * hw0);
    ctx.lineTo(buf.sx[j + 1] + buf.wx[j + 1] * hw1, buf.sy[j + 1] + buf.wy[j + 1] * hw1);
    ctx.lineTo(buf.sx[j + 1] - buf.wx[j + 1] * hw1, buf.sy[j + 1] - buf.wy[j + 1] * hw1);
    ctx.lineTo(buf.sx[j] - buf.wx[j] * hw0, buf.sy[j] - buf.wy[j] * hw0);
    ctx.closePath();
    ctx.fillStyle = rgba(localRgb, alpha);
    ctx.fill();
  }
  ctx.restore();

  // 3. 수백 가닥 미세한 머리카락 비단 선 (띠별·분산 대역별 배치 스트로크)
  ctx.save();
  ctx.lineCap = 'round';
  ctx.lineJoin = 'round';
  const compactLineBoost = width < 480 ? 0.88 : 1.0;

  for (let idx = 0; idx < ribbonOrder.length; idx += 1) {
    const r = ribbonOrder[idx];
    const spec = RIBBONS[r];
    const buf = buffers[r];

    for (let band = 0; band < BAND_COUNT; band += 1) {
      const [c0, c1, c2, c3] = pickPaletteStops(palette, spec.paletteShift, band);
      const isEdgeBand = band === 0 || band === BAND_COUNT - 1;
      const isCoreBand = band === 1 || band === 2;

      const baseAlpha =
        (palette.isDark ? (isCoreBand ? 0.27 : 0.19) : isCoreBand ? 0.28 : 0.2) *
        spec.strandWeight *
        (isEdgeBand ? 0.88 : 1.0);

      const waveShift = 0.09 * Math.sin(phase + r * 1.15 + band * 0.45);
      const grad = ctx.createLinearGradient(buf.sx[0], buf.sy[0], buf.sx[segments], buf.sy[segments]);
      grad.addColorStop(0, rgba(c0, 0));
      grad.addColorStop(0.13, rgba(c0, baseAlpha * 0.72));
      grad.addColorStop(Math.max(0.22, Math.min(0.52, 0.37 + waveShift)), rgba(c1, baseAlpha));
      grad.addColorStop(Math.max(0.55, Math.min(0.78, 0.64 + waveShift * 0.75)), rgba(c2, baseAlpha * 0.96));
      grad.addColorStop(0.87, rgba(c3, baseAlpha * 0.68));
      grad.addColorStop(1, rgba(c3, 0));

      ctx.strokeStyle = grad;
      ctx.lineWidth = (isCoreBand ? 0.88 : isEdgeBand ? 0.54 : 0.72) * compactLineBoost;
      ctx.beginPath();

      let seen = 0;
      let nextPick = 0;
      for (let sIdx = 0; sIdx < STRAND_SEEDS.length; sIdx += 1) {
        const strand = STRAND_SEEDS[sIdx];
        if (strand.ribbon !== r || strand.band !== band) continue;
        if (seen < nextPick) {
          seen += 1;
          continue;
        }
        seen += 1;
        nextPick += strandStride;

        const flutterA = spec.flutterAmp * strand.flutterScale;
        const flutterH = spec.hFlutter;
        for (let j = 0; j < pointCount; j += 1) {
          const u = j / segments;
          const wave = Math.sin(Math.PI * strand.freq * u + strand.phase + flutterH * phase);
          const vEff = strand.v + flutterA * wave * buf.taper[j];
          const pScale = FOV / (FOV + buf.sz[j] + vEff * buf.wz[j] * 0.16);
          const offset = vEff * buf.halfW[j] * strand.ampBias * pScale;
          tmpX[j] = buf.sx[j] + buf.wx[j] * offset;
          tmpY[j] = buf.sy[j] + buf.wy[j] * offset;
        }
        drawSmoothPolyline(ctx, tmpX, tmpY, pointCount);
      }
      ctx.stroke();
    }

    // 4. 비단 접힘 능선의 광택 실(Caustic Specular Filaments) — 빛의 물결이 띠를 따라 이동
    const crestOffsets = [-0.86, 0.0, 0.86];
    ctx.save();
    ctx.globalCompositeOperation = palette.isDark ? 'lighter' : 'source-over';
    const shimmerCenter = 0.5 + 0.22 * Math.sin(phase * 2 + r * 1.4);
    for (let cIdx = 0; cIdx < crestOffsets.length; cIdx += 1) {
      const vCrest = crestOffsets[cIdx];
      const highlightRgb =
        cIdx === 0 ? palette.sky : cIdx === 1 ? palette.glint : palette.pink;
      const crestAlpha = palette.isDark
        ? cIdx === 1
          ? 0.46
          : 0.36
        : cIdx === 1
          ? 0.72
          : 0.42;

      const cg = ctx.createLinearGradient(buf.sx[0], buf.sy[0], buf.sx[segments], buf.sy[segments]);
      cg.addColorStop(0, rgba(highlightRgb, 0));
      cg.addColorStop(Math.max(0.14, shimmerCenter - 0.24), rgba(highlightRgb, crestAlpha * 0.65));
      cg.addColorStop(shimmerCenter, rgba(palette.glint, crestAlpha));
      cg.addColorStop(Math.min(0.86, shimmerCenter + 0.24), rgba(palette.mint, crestAlpha * 0.78));
      cg.addColorStop(1, rgba(palette.mint, 0));

      ctx.beginPath();
      for (let j = 0; j < pointCount; j += 1) {
        const u = j / segments;
        const micro = 0.06 * Math.sin(TAU * 2 * u + cIdx * 2.1 + spec.hTwist * phase);
        const vPos = vCrest + micro;
        const pScale = FOV / (FOV + buf.sz[j] + vPos * buf.wz[j] * 0.16);
        const offset = vPos * buf.halfW[j] * (0.9 + 0.14 * buf.fold[j]) * pScale;
        tmpX[j] = buf.sx[j] + buf.wx[j] * offset;
        tmpY[j] = buf.sy[j] + buf.wy[j] * offset;
      }
      drawSmoothPolyline(ctx, tmpX, tmpY, pointCount);
      ctx.strokeStyle = cg;
      ctx.lineWidth = (cIdx === 1 ? 1.15 : 0.82) * compactLineBoost;
      ctx.stroke();
    }
    ctx.restore();
  }
  ctx.restore();

  // 5. 섬세한 3차원 별가루와 4각 미세 반짝임
  ctx.save();
  ctx.globalCompositeOperation = palette.isDark ? 'lighter' : 'source-over';
  const spanX = width * (width / Math.max(1, height) < 2.0 ? 0.42 : 0.45);
  const spanY = height * (width / Math.max(1, height) < 2.0 ? 0.38 : 0.42);
  const activeDust = Math.min(dustCount, DUST_SEEDS.length);

  for (let i = 0; i < activeDust; i += 1) {
    const d = DUST_SEEDS[i];
    const buf = buffers[d.ribbon];
    const rawU = (d.u0 + (d.speedMul * phase) / TAU) % 1;
    const u = rawU < 0 ? rawU + 1 : rawU;
    const fIdx = u * segments;
    const j0 = Math.min(segments - 1, Math.floor(fIdx));
    const frac = fIdx - j0;

    const sx = buf.sx[j0] + (buf.sx[j0 + 1] - buf.sx[j0]) * frac;
    const sy = buf.sy[j0] + (buf.sy[j0 + 1] - buf.sy[j0]) * frac;
    const wx = buf.wx[j0] + (buf.wx[j0 + 1] - buf.wx[j0]) * frac;
    const wy = buf.wy[j0] + (buf.wy[j0 + 1] - buf.wy[j0]) * frac;
    const hw = buf.halfW[j0] + (buf.halfW[j0 + 1] - buf.halfW[j0]) * frac;
    const z = buf.sz[j0] + (buf.sz[j0 + 1] - buf.sz[j0]) * frac + d.zSpread;

    const scale = FOV / (FOV + z);
    const px = sx + wx * hw * d.vSpread * 0.72 + Math.sin(d.twinklePhase + phase) * spanX * 0.025;
    const py = sy + wy * hw * d.vSpread * 0.72 + d.yJitter * spanY * 0.55;

    const life = Math.pow(Math.sin(Math.PI * u), 1.45);
    const twinkle = 0.42 + 0.58 * (0.5 + 0.5 * Math.sin(d.twinkleFreq * phase + d.twinklePhase));
    const alpha = life * twinkle * (palette.isDark ? 0.92 : 0.82);
    if (alpha < 0.04) continue;

    const col = pickDustColor(palette, d.colorIndex);
    const rad = d.radius * Math.max(0.7, Math.min(1.35, scale));

    if (d.kind === 0) {
      ctx.fillStyle = rgba(col, alpha);
      ctx.beginPath();
      ctx.arc(px, py, rad, 0, TAU);
      ctx.fill();
    } else if (d.kind === 1) {
      ctx.fillStyle = rgba(col, alpha * 0.24);
      ctx.beginPath();
      ctx.arc(px, py, rad * 2.35, 0, TAU);
      ctx.fill();
      ctx.fillStyle = rgba(palette.isDark ? palette.glint : col, alpha * 0.92);
      ctx.beginPath();
      ctx.arc(px, py, rad * 0.72, 0, TAU);
      ctx.fill();
    } else {
      const arm = rad * (3.2 + 1.6 * twinkle);
      ctx.strokeStyle = rgba(col, alpha * 0.75);
      ctx.lineWidth = 0.75;
      ctx.beginPath();
      ctx.moveTo(px - arm, py);
      ctx.lineTo(px + arm, py);
      ctx.moveTo(px, py - arm);
      ctx.lineTo(px, py + arm);
      ctx.stroke();

      ctx.fillStyle = rgba(palette.isDark ? palette.glint : col, Math.min(1, alpha * 1.05));
      ctx.beginPath();
      ctx.arc(px, py, rad * 0.85, 0, TAU);
      ctx.fill();
    }
  }
  ctx.restore();

  // 6. 네 가장자리를 부드럽게 감쇠해 어떤 비율에서도 깎이지 않도록 마무리
  drawEdgeFeather(ctx, width, height, maskCache);
}

function InkFieldFallbackSvg({ uid }: { uid: string }): React.ReactElement {
  const gA = `${uid}-a`;
  const gB = `${uid}-b`;
  const gC = `${uid}-c`;
  const gVeil = `${uid}-v`;

  return (
    <div className="ink-field__fallback" aria-hidden="true">
      <svg
        className="ink-field__fallback-svg"
        viewBox="0 0 1200 360"
        preserveAspectRatio="xMidYMid slice"
        aria-hidden="true"
        focusable="false"
      >
        <defs>
          <linearGradient id={gA} x1="4%" y1="30%" x2="96%" y2="70%">
            <stop offset="0%" stopColor="var(--ink-cobalt)" stopOpacity="0" />
            <stop offset="18%" stopColor="var(--ink-deep)" stopOpacity="0.82" />
            <stop offset="46%" stopColor="var(--ink-violet)" stopOpacity="0.92" />
            <stop offset="72%" stopColor="var(--ink-pink)" stopOpacity="0.86" />
            <stop offset="88%" stopColor="var(--ink-mint)" stopOpacity="0.72" />
            <stop offset="100%" stopColor="var(--ink-sky)" stopOpacity="0" />
          </linearGradient>
          <linearGradient id={gB} x1="6%" y1="72%" x2="94%" y2="28%">
            <stop offset="0%" stopColor="var(--ink-sky)" stopOpacity="0" />
            <stop offset="22%" stopColor="var(--ink-mint)" stopOpacity="0.78" />
            <stop offset="50%" stopColor="var(--ink-cobalt)" stopOpacity="0.9" />
            <stop offset="76%" stopColor="var(--ink-orchid)" stopOpacity="0.84" />
            <stop offset="100%" stopColor="var(--ink-pink)" stopOpacity="0" />
          </linearGradient>
          <linearGradient id={gC} x1="10%" y1="50%" x2="90%" y2="50%">
            <stop offset="0%" stopColor="var(--ink-glint)" stopOpacity="0" />
            <stop offset="30%" stopColor="var(--ink-sky)" stopOpacity="0.68" />
            <stop offset="52%" stopColor="var(--ink-glint)" stopOpacity="0.9" />
            <stop offset="76%" stopColor="var(--ink-pink)" stopOpacity="0.65" />
            <stop offset="100%" stopColor="var(--ink-mint)" stopOpacity="0" />
          </linearGradient>
          <linearGradient id={gVeil} x1="8%" y1="20%" x2="92%" y2="80%">
            <stop offset="0%" stopColor="var(--ink-cobalt)" stopOpacity="0" />
            <stop offset="30%" stopColor="var(--ink-violet)" stopOpacity="var(--ink-veil-opacity)" />
            <stop offset="64%" stopColor="var(--ink-pink)" stopOpacity="var(--ink-veil-opacity)" />
            <stop offset="86%" stopColor="var(--ink-mint)" stopOpacity="0.18" />
            <stop offset="100%" stopColor="var(--ink-sky)" stopOpacity="0" />
          </linearGradient>
        </defs>

        <g className="ink-field__fb-band ink-field__fb-band--a" fill="none" strokeLinecap="round">
          <path
            d="M 80 210 C 260 54, 480 42, 625 138 C 770 234, 945 268, 1120 132"
            stroke={`url(#${gVeil})`}
            strokeWidth="52"
          />
          <path d="M 88 206 C 266 56, 484 44, 626 138 C 768 232, 944 264, 1114 134" stroke={`url(#${gA})`} strokeWidth="1.5" opacity="var(--ink-strand-opacity)" />
          <path d="M 96 218 C 274 70, 488 58, 632 150 C 776 242, 948 256, 1108 144" stroke={`url(#${gA})`} strokeWidth="1.05" opacity="0.58" />
          <path d="M 104 196 C 276 42, 478 36, 618 128 C 760 220, 938 272, 1104 124" stroke={`url(#${gB})`} strokeWidth="0.95" opacity="0.54" />
          <path d="M 114 226 C 284 82, 494 68, 638 158 C 782 248, 950 248, 1098 152" stroke={`url(#${gA})`} strokeWidth="0.75" opacity="0.46" />
          <path d="M 118 204 C 282 52, 482 48, 624 136 C 764 224, 940 260, 1100 132" stroke={`url(#${gC})`} strokeWidth="1.15" opacity="0.72" />
        </g>

        <g className="ink-field__fb-band ink-field__fb-band--b" fill="none" strokeLinecap="round">
          <path
            d="M 92 146 C 276 296, 492 304, 636 212 C 780 120, 956 88, 1116 226"
            stroke={`url(#${gVeil})`}
            strokeWidth="46"
          />
          <path d="M 98 148 C 280 294, 496 300, 636 212 C 776 124, 952 94, 1108 224" stroke={`url(#${gB})`} strokeWidth="1.45" opacity="var(--ink-strand-opacity)" />
          <path d="M 106 136 C 288 282, 502 288, 642 200 C 782 112, 956 104, 1100 214" stroke={`url(#${gA})`} strokeWidth="1.0" opacity="0.56" />
          <path d="M 114 158 C 294 306, 488 310, 630 224 C 772 136, 948 86, 1096 232" stroke={`url(#${gB})`} strokeWidth="0.85" opacity="0.5" />
          <path d="M 122 144 C 296 290, 498 294, 638 208 C 778 120, 950 96, 1092 220" stroke={`url(#${gC})`} strokeWidth="1.05" opacity="0.68" />
        </g>

        <g className="ink-field__fb-band ink-field__fb-band--c" fill="none" strokeLinecap="round">
          <path d="M 148 252 C 330 132, 504 282, 660 162 C 816 42, 962 198, 1068 112" stroke={`url(#${gB})`} strokeWidth="1.25" opacity="0.64" />
          <path d="M 156 262 C 338 144, 510 292, 666 172 C 822 54, 966 208, 1060 122" stroke={`url(#${gA})`} strokeWidth="0.85" opacity="0.52" />
          <path d="M 164 242 C 324 122, 498 272, 654 154 C 810 34, 956 190, 1054 104" stroke={`url(#${gC})`} strokeWidth="0.95" opacity="0.62" />
        </g>

        <g className="ink-field__fb-dust" opacity="var(--ink-dust-opacity)">
          <circle cx="238" cy="116" r="1.5" fill="var(--ink-sky)" />
          <circle cx="318" cy="242" r="1.3" fill="var(--ink-pink)" />
          <circle cx="426" cy="96" r="1.7" fill="var(--ink-cobalt)" />
          <circle cx="514" cy="264" r="1.4" fill="var(--ink-mint)" />
          <circle cx="678" cy="108" r="1.6" fill="var(--ink-violet)" />
          <circle cx="774" cy="246" r="1.5" fill="var(--ink-pink)" />
          <circle cx="886" cy="126" r="1.7" fill="var(--ink-mint)" />
          <circle cx="964" cy="212" r="1.3" fill="var(--ink-sky)" />
          <path d="M 378 134 L 382 142 L 390 146 L 382 150 L 378 158 L 374 150 L 366 146 L 374 142 Z" fill="var(--ink-cobalt)" opacity="0.72" />
          <path d="M 812 162 L 815 169 L 822 172 L 815 175 L 812 182 L 809 175 L 802 172 L 809 169 Z" fill="var(--ink-mint)" opacity="0.78" />
          <path d="M 612 72 L 614 78 L 620 80 L 614 82 L 612 88 L 610 82 L 604 80 L 610 78 Z" fill="var(--ink-pink)" opacity="0.76" />
        </g>
      </svg>
    </div>
  );
}

export function InkField({ className, still = false }: InkFieldProps): React.ReactElement {
  const uid = useId().replace(/:/g, '');
  const rootRef = useRef<HTMLDivElement | null>(null);
  const canvasRef = useRef<HTMLCanvasElement | null>(null);
  const [canvasReady, setCanvasReady] = useState(false);
  const [canvasUnsupported, setCanvasUnsupported] = useState(false);
  const [reducedMotion, setReducedMotion] = useState<boolean>(() => detectReducedMotion());

  useEffect(() => {
    if (typeof window === 'undefined' || typeof window.matchMedia !== 'function') return;
    const mq = window.matchMedia('(prefers-reduced-motion: reduce)');
    const sync = () => setReducedMotion(mq.matches);
    sync();
    return subscribeMediaQuery(mq, sync);
  }, []);

  const isStill = still || reducedMotion;

  useEffect(() => {
    const root = rootRef.current;
    const canvas = canvasRef.current;
    if (!root || !canvas || canvasUnsupported) return;

    let ctx: CanvasRenderingContext2D | null = null;
    try {
      ctx = canvas.getContext('2d', { alpha: true });
    } catch {
      ctx = null;
    }

    if (!ctx) {
      setCanvasUnsupported(true);
      setCanvasReady(false);
      return;
    }

    let disposed = false;
    let rafId = 0;
    let width = 0;
    let height = 0;
    let dpr = 1;
    let phase = isStill ? STILL_PHASE : 0;
    let lastTickMs = 0;
    let lastDrawMs = 0;
    let inView = true;
    let hidden = typeof document !== 'undefined' && Boolean(document.hidden);
    let palette: ThemePalette = detectDarkSurface(root) ? DARK_PALETTE : LIGHT_PALETTE;
    let thermalLevel = 0;
    let emaRenderMs = 4;
    let slowStreak = 0;
    let fastStreak = 0;
    let announcedReady = false;

    const buffers: RibbonBuffers[] = RIBBONS.map(() => ({
      sx: new Float32Array(MAX_SEGMENTS + 1),
      sy: new Float32Array(MAX_SEGMENTS + 1),
      sz: new Float32Array(MAX_SEGMENTS + 1),
      wx: new Float32Array(MAX_SEGMENTS + 1),
      wy: new Float32Array(MAX_SEGMENTS + 1),
      wz: new Float32Array(MAX_SEGMENTS + 1),
      halfW: new Float32Array(MAX_SEGMENTS + 1),
      fold: new Float32Array(MAX_SEGMENTS + 1),
      taper: new Float32Array(MAX_SEGMENTS + 1),
      meanZ: 0,
    }));
    const quads: QuadEntry[] = [];
    const tmpX = new Float32Array(MAX_SEGMENTS + 1);
    const tmpY = new Float32Array(MAX_SEGMENTS + 1);
    const maskCache: MaskCache = { w: 0, h: 0, hGrad: null, vGrad: null };

    const measureCanvas = (): boolean => {
      const rect = root.getBoundingClientRect();
      const nextW = Math.max(0, Math.round(rect.width || root.clientWidth || 0));
      const nextH = Math.max(0, Math.round(rect.height || root.clientHeight || 0));
      if (nextW < 2 || nextH < 2) {
        width = 0;
        height = 0;
        return false;
      }

      const rawDpr = typeof window !== 'undefined' && window.devicePixelRatio ? window.devicePixelRatio : 1;
      const area = nextW * nextH;
      const maxDpr = thermalLevel >= 2 ? 1.25 : area > 260000 ? 1.5 : 2;
      const nextDpr = Math.max(1, Math.min(rawDpr, maxDpr));

      const pixelW = Math.max(1, Math.round(nextW * nextDpr));
      const pixelH = Math.max(1, Math.round(nextH * nextDpr));
      const changed = nextW !== width || nextH !== height || nextDpr !== dpr;

      width = nextW;
      height = nextH;
      dpr = nextDpr;
      if (canvas.width !== pixelW || canvas.height !== pixelH) {
        canvas.width = pixelW;
        canvas.height = pixelH;
      }
      return changed;
    };

    const drawNow = (currentPhase: number) => {
      if (disposed || !ctx || width < 2 || height < 2) return;
      const startMs = typeof performance !== 'undefined' ? performance.now() : Date.now();
      renderInkFrame(
        ctx,
        buffers,
        quads,
        tmpX,
        tmpY,
        maskCache,
        width,
        height,
        dpr,
        currentPhase,
        palette,
        thermalLevel,
      );
      const elapsedMs = (typeof performance !== 'undefined' ? performance.now() : Date.now()) - startMs;
      emaRenderMs = emaRenderMs * 0.85 + elapsedMs * 0.15;

      if (!isStill) {
        if (emaRenderMs > 11.5) {
          slowStreak += 1;
          fastStreak = 0;
          if (slowStreak >= 18 && thermalLevel < 2) {
            thermalLevel += 1;
            slowStreak = 0;
            measureCanvas();
          }
        } else if (emaRenderMs < 4.5) {
          fastStreak += 1;
          slowStreak = 0;
          if (fastStreak >= 90 && thermalLevel > 0) {
            thermalLevel -= 1;
            fastStreak = 0;
            measureCanvas();
          }
        } else {
          slowStreak = 0;
          fastStreak = 0;
        }
      }

      if (!announcedReady) {
        announcedReady = true;
        setCanvasReady(true);
      }
    };

    const stopLoop = () => {
      if (rafId !== 0 && typeof cancelAnimationFrame === 'function') {
        cancelAnimationFrame(rafId);
      }
      rafId = 0;
      lastTickMs = 0;
    };

    const canAnimate = (): boolean => !disposed && !isStill && !hidden && inView && width >= 2 && height >= 2;

    const tick = (nowMs: number) => {
      rafId = 0;
      if (!canAnimate()) return;

      const minIntervalMs = thermalLevel >= 1 ? 28 : 13;
      if (lastDrawMs === 0 || nowMs - lastDrawMs >= minIntervalMs) {
        const dtSec = lastTickMs > 0 ? Math.min(Math.max((nowMs - lastTickMs) / 1000, 0), 0.05) : 0;
        lastTickMs = nowMs;
        lastDrawMs = nowMs;
        phase = (phase + (dtSec / LOOP_SECONDS) * TAU) % TAU;
        drawNow(phase);
      }

      if (canAnimate() && typeof requestAnimationFrame === 'function') {
        rafId = requestAnimationFrame(tick);
      }
    };

    const syncLoop = (forceRedraw: boolean) => {
      if (disposed) return;
      if (isStill) {
        stopLoop();
        if (forceRedraw) drawNow(STILL_PHASE);
        return;
      }
      if (!canAnimate()) {
        stopLoop();
        return;
      }
      if (forceRedraw) drawNow(phase);
      if (rafId === 0 && typeof requestAnimationFrame === 'function') {
        lastTickMs = 0;
        rafId = requestAnimationFrame(tick);
      }
    };

    const refreshTheme = () => {
      const nextPalette = detectDarkSurface(root) ? DARK_PALETTE : LIGHT_PALETTE;
      if (nextPalette.isDark !== palette.isDark) {
        palette = nextPalette;
        drawNow(isStill ? STILL_PHASE : phase);
      }
    };

    const handleResize = () => {
      measureCanvas();
      syncLoop(true);
    };

    const handleVisibility = () => {
      hidden = typeof document !== 'undefined' && Boolean(document.hidden);
      syncLoop(false);
    };

    measureCanvas();
    syncLoop(true);

    let resizeObserver: ResizeObserver | null = null;
    if (typeof ResizeObserver === 'function') {
      resizeObserver = new ResizeObserver(handleResize);
      resizeObserver.observe(root);
    } else if (typeof window !== 'undefined') {
      window.addEventListener('resize', handleResize);
    }

    let intersectionObserver: IntersectionObserver | null = null;
    if (typeof IntersectionObserver === 'function') {
      intersectionObserver = new IntersectionObserver(
        (entries) => {
          const entry = entries[entries.length - 1];
          if (!entry) return;
          inView = entry.isIntersecting;
          syncLoop(false);
        },
        { threshold: 0.01 },
      );
      intersectionObserver.observe(root);
    }

    let themeObserver: MutationObserver | null = null;
    if (typeof MutationObserver === 'function' && typeof document !== 'undefined' && document.documentElement) {
      themeObserver = new MutationObserver(refreshTheme);
      themeObserver.observe(document.documentElement, {
        attributes: true,
        attributeFilter: ['data-theme', 'class', 'style'],
      });
    }

    let unsubColorScheme = () => {};
    if (typeof window !== 'undefined' && typeof window.matchMedia === 'function') {
      const mq = window.matchMedia('(prefers-color-scheme: dark)');
      unsubColorScheme = subscribeMediaQuery(mq, refreshTheme);
    }

    if (typeof document !== 'undefined') {
      document.addEventListener('visibilitychange', handleVisibility);
    }

    return () => {
      disposed = true;
      stopLoop();
      if (resizeObserver) resizeObserver.disconnect();
      else if (typeof window !== 'undefined') window.removeEventListener('resize', handleResize);
      if (intersectionObserver) intersectionObserver.disconnect();
      if (themeObserver) themeObserver.disconnect();
      unsubColorScheme();
      if (typeof document !== 'undefined') {
        document.removeEventListener('visibilitychange', handleVisibility);
      }
    };
  }, [isStill, canvasUnsupported]);

  const rootClass = [
    'ink-field',
    isStill ? 'ink-field--still' : '',
    canvasReady && !canvasUnsupported ? 'ink-field--canvas-ready' : '',
    canvasUnsupported ? 'ink-field--fallback' : '',
    className || '',
  ]
    .filter(Boolean)
    .join(' ');

  return (
    <div ref={rootRef} className={rootClass} aria-hidden="true">
      {!canvasUnsupported && (
        <canvas ref={canvasRef} className="ink-field__canvas" aria-hidden="true" />
      )}
      {(!canvasReady || canvasUnsupported) && <InkFieldFallbackSvg uid={uid} />}
    </div>
  );
}
