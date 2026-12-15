import React from 'react';
import {AbsoluteFill, Img, OffthreadVideo, interpolate, staticFile, Easing} from 'remotion';
import {balanceLines, ease, fitSize, useEnterExit} from '../anim';
import {DISPLAY, FONT} from '../fonts';
import {Box, Theme} from '../types';

type Base = {box: Box; zones: Record<string, any>; theme: Theme; dur: number; W: number; H: number};

// 1.25 = phone-readable scale; every card still shrinks to fit its zone.
const unit = (W: number, H: number) => (Math.min(W, H) / 1080) * 1.25;

const cardStyle = (t: Theme, u: number): React.CSSProperties => {
  const glass = t.style === 'glass';
  return {
    background: glass ? 'rgba(11,17,27,0.90)' : t.card_bg,
    color: glass ? '#FFFFFF' : t.card_text,
    borderRadius: t.radius * u,
    boxShadow:
      t.style === 'minimal'
        ? `0 ${8 * u}px ${28 * u}px rgba(0,0,0,0.22)`
        : `0 ${18 * u}px ${50 * u}px rgba(0,0,0,0.30), 0 ${2 * u}px ${6 * u}px rgba(0,0,0,0.16)`,
    border: glass ? `${1.5 * u}px solid rgba(255,255,255,0.14)` : 'none',
    fontFamily: FONT,
  };
};

const muted = (t: Theme) => (t.style === 'glass' ? 'rgba(255,255,255,0.68)' : t.card_muted);

/** Positions children centered in a zone with the standard entrance/exit. */
const InZone: React.FC<{
  box: Box;
  dur: number;
  align?: 'center' | 'top' | 'bottom';
  hAlign?: 'center' | 'left';
  from?: 'up' | 'left' | 'scale';
  children: React.ReactNode;
}> = ({box, dur, align = 'center', hAlign = 'center', from = 'up', children}) => {
  const {enter, exit} = useEnterExit(dur);
  const v = Math.min(enter, exit);
  const tx = from === 'left' ? (1 - enter) * -60 : 0;
  const ty = from === 'up' ? (1 - enter) * 34 + (1 - exit) * 14 : (1 - exit) * 10;
  const sc = from === 'scale' ? 0.9 + 0.1 * enter : 1;
  return (
    <div
      style={{
        position: 'absolute',
        left: box.x,
        top: box.y,
        width: box.w,
        height: box.h,
        display: 'flex',
        flexDirection: 'column',
        alignItems: hAlign === 'left' ? 'flex-start' : 'center',
        justifyContent: align === 'top' ? 'flex-start' : align === 'bottom' ? 'flex-end' : 'center',
      }}
    >
      <div style={{opacity: v, transform: `translate(${tx}px, ${ty}px) scale(${sc})`, maxWidth: '100%'}}>{children}</div>
    </div>
  );
};

// ------------------------------------------------------------------ headline

export const HookTitle: React.FC<Base & {text: string}> = ({box, dur, W, H, text, theme}) => {
  const u = unit(W, H);
  const lines = balanceLines(text, 3, 20);
  const longest = Math.max(...lines.map((l) => l.length));
  let size = fitSize(box.w * 0.86, longest, 70 * u, 0.6);
  size = Math.min(size, (box.h - 10) / (lines.length * 1.32));
  const {frame} = useEnterExit(dur);
  return (
    <InZone box={box} dur={dur} align={box.h > 400 ? 'center' : 'top'} from="up">
      <div style={{display: 'flex', flexDirection: 'column', alignItems: 'center', gap: size * 0.1}}>
        {lines.map((l, i) => {
          const p = ease(frame, i * 3, i * 3 + 10);
          return (
            <div
              key={i}
              style={{
                fontFamily: DISPLAY,
                fontWeight: 900,
                fontSize: size,
                lineHeight: 1.12,
                padding: `${size * 0.1}px ${size * 0.32}px`,
                background: '#FFFFFF',
                color: '#111111',
                borderRadius: size * 0.22,
                boxShadow: `0 ${6 * u}px ${22 * u}px rgba(0,0,0,0.25)`,
                opacity: p,
                transform: `translateY(${(1 - p) * 16}px)`,
                letterSpacing: -0.5 * u,
                whiteSpace: 'nowrap',
              }}
            >
              {l}
            </div>
          );
        })}
      </div>
    </InZone>
  );
};

// ------------------------------------------------------------------ lower third

export const LowerThird: React.FC<Base & {name: string; subtitle?: string}> = ({box, dur, W, H, theme, name, subtitle}) => {
  const u = unit(W, H);
  const {frame, exit} = useEnterExit(dur);
  const reveal = ease(frame, 0, 14);
  return (
    <div style={{position: 'absolute', left: box.x, top: box.y + box.h - 150 * u, opacity: exit}}>
      <div
        style={{
          ...cardStyle(theme, u),
          display: 'flex',
          alignItems: 'stretch',
          clipPath: `inset(0 ${(1 - reveal) * 100}% 0 0 round ${theme.radius * u}px)`,
          padding: `${18 * u}px ${30 * u}px ${18 * u}px ${18 * u}px`,
          gap: 18 * u,
        }}
      >
        <div style={{width: 8 * u, borderRadius: 4 * u, background: theme.accent}} />
        <div>
          <div style={{fontSize: 46 * u, fontWeight: 800, lineHeight: 1.1, letterSpacing: -0.4 * u}}>{name}</div>
          {subtitle ? (
            <div style={{fontSize: 28 * u, fontWeight: 600, color: muted(theme), marginTop: 4 * u}}>{subtitle}</div>
          ) : null}
        </div>
      </div>
    </div>
  );
};

// ------------------------------------------------------------------ callout

export const Callout: React.FC<Base & {text: string}> = ({box, dur, W, H, theme, text}) => {
  const u = unit(W, H);
  const {frame} = useEnterExit(dur);
  const wipe = ease(frame, 2, 13);
  const size = fitSize(box.w * 0.85, text.length, 66 * u, 0.62);
  return (
    <InZone box={box} dur={dur} from="scale">
      <div
        style={{
          fontFamily: DISPLAY,
          fontWeight: 900,
          fontSize: size,
          lineHeight: 1.05,
          color: theme.accent_text,
          background: theme.accent,
          padding: `${size * 0.18}px ${size * 0.4}px`,
          borderRadius: size * 0.2,
          transform: 'rotate(-1.5deg)',
          clipPath: `inset(0 ${(1 - wipe) * 100}% 0 0 round ${size * 0.2}px)`,
          boxShadow: `0 ${10 * u}px ${30 * u}px rgba(0,0,0,0.28)`,
          whiteSpace: 'nowrap',
          letterSpacing: -0.3 * u,
        }}
      >
        {text}
      </div>
    </InZone>
  );
};

// ------------------------------------------------------------------ price

const TagIcon: React.FC<{size: number; color: string; bg: string}> = ({size, color, bg}) => (
  <div style={{width: size, height: size, borderRadius: size / 2, background: bg, display: 'flex', alignItems: 'center', justifyContent: 'center', flexShrink: 0}}>
    <svg width={size * 0.55} height={size * 0.55} viewBox="0 0 24 24" fill="none">
      <path d="M3 12V4a1 1 0 0 1 1-1h8l9 9-9 9-9-9z" stroke={color} strokeWidth={2.4} strokeLinejoin="round" />
      <circle cx="8" cy="8" r="1.8" fill={color} />
    </svg>
  </div>
);

export const PriceTag: React.FC<Base & {amount: string; per?: string; label?: string}> = ({box, dur, W, H, theme, amount, per, label}) => {
  const u = unit(W, H);
  const s = Math.min(1, box.h / (230 * u));
  return (
    <InZone box={box} dur={dur} from="scale">
      <div style={{...cardStyle(theme, u), display: 'flex', alignItems: 'center', gap: 26 * u * s, padding: `${26 * u * s}px ${40 * u * s}px ${26 * u * s}px ${28 * u * s}px`}}>
        <TagIcon size={92 * u * s} color={theme.accent_text} bg={theme.accent} />
        <div>
          {label ? <div style={{fontSize: 30 * u * s, fontWeight: 700, color: muted(theme), marginBottom: 2 * u}}>{label}</div> : null}
          <div style={{display: 'flex', alignItems: 'baseline', gap: 6 * u}}>
            <span style={{fontFamily: DISPLAY, fontSize: 96 * u * s, fontWeight: 900, lineHeight: 1, letterSpacing: -2 * u}}>{amount}</span>
            {per ? <span style={{fontSize: 36 * u * s, fontWeight: 700, color: muted(theme)}}>{per}</span> : null}
          </div>
        </div>
      </div>
    </InZone>
  );
};

// ------------------------------------------------------------------ steps

export const StepCard: React.FC<Base & {number: number; total?: number; text: string}> = ({box, dur, W, H, theme, number, total, text}) => {
  const u = unit(W, H);
  const s = Math.min(1, box.h / (200 * u));
  const size = Math.min(46 * u * s, fitSize(box.w * 0.62, text.length, 46 * u * s, 0.56));
  return (
    <InZone box={box} dur={dur} from="left">
      <div style={{...cardStyle(theme, u), padding: `${24 * u * s}px ${34 * u * s}px ${24 * u * s}px ${24 * u * s}px`, maxWidth: box.w}}>
        <div style={{display: 'flex', alignItems: 'center', gap: 22 * u * s}}>
          <div style={{width: 84 * u * s, height: 84 * u * s, borderRadius: 42 * u * s, background: theme.accent, color: theme.accent_text, display: 'flex', alignItems: 'center', justifyContent: 'center', fontFamily: DISPLAY, fontWeight: 900, fontSize: 46 * u * s, flexShrink: 0}}>
            {number}
          </div>
          <div>
            <div style={{fontSize: 24 * u * s, fontWeight: 700, color: muted(theme), textTransform: 'uppercase', letterSpacing: 2 * u}}>
              Step {number}
              {total ? ` of ${total}` : ''}
            </div>
            <div style={{fontSize: size, fontWeight: 800, lineHeight: 1.15, letterSpacing: -0.3 * u}}>{text}</div>
          </div>
        </div>
        {total && total > 1 ? (
          <div style={{display: 'flex', gap: 8 * u, marginTop: 16 * u * s}}>
            {Array.from({length: total}).map((_, i) => (
              <div key={i} style={{flex: 1, height: 7 * u, borderRadius: 4 * u, background: i < number ? theme.accent : theme.style === 'glass' ? 'rgba(255,255,255,0.18)' : 'rgba(0,0,0,0.10)'}} />
            ))}
          </div>
        ) : null}
      </div>
    </InZone>
  );
};

// ------------------------------------------------------------------ statistic

export const StatCallout: React.FC<Base & {value: string; label?: string; source?: string}> = ({box, dur, W, H, theme, value, label, source}) => {
  const u = unit(W, H);
  const s = Math.min(1, box.h / (250 * u));
  const {frame} = useEnterExit(dur);
  const m = value.match(/([\d.,]+)/);
  const target = m ? parseFloat(m[1].replace(/,/g, '')) : NaN;
  const p = interpolate(frame, [4, 24], [0, 1], {extrapolateLeft: 'clamp', extrapolateRight: 'clamp', easing: Easing.out(Easing.cubic)});
  const decimals = m && m[1].includes('.') ? m[1].split('.')[1].length : 0;
  const shown = isNaN(target) ? value : value.replace(m![1], (target * p).toFixed(decimals));
  const pct = value.includes('%') && target <= 100 ? target / 100 : null;
  return (
    <InZone box={box} dur={dur} from="scale">
      <div style={{...cardStyle(theme, u), padding: `${24 * u * s}px ${40 * u * s}px`, minWidth: 420 * u * s, maxWidth: box.w, textAlign: 'center'}}>
        <div style={{fontFamily: DISPLAY, fontWeight: 900, fontSize: 112 * u * s, lineHeight: 1, color: theme.style === 'glass' ? theme.accent : theme.card_text, letterSpacing: -3 * u}}>{shown}</div>
        {pct !== null ? (
          <div style={{height: 12 * u * s, borderRadius: 6 * u, background: theme.style === 'glass' ? 'rgba(255,255,255,0.16)' : 'rgba(0,0,0,0.08)', margin: `${14 * u * s}px 0`}}>
            <div style={{height: '100%', width: `${pct * p * 100}%`, borderRadius: 6 * u, background: theme.accent}} />
          </div>
        ) : null}
        {label ? <div style={{fontSize: 34 * u * s, fontWeight: 700, color: muted(theme), lineHeight: 1.2}}>{label}</div> : null}
        {source ? <div style={{fontSize: 20 * u * s, fontWeight: 500, color: muted(theme), marginTop: 8 * u}}>Source: {source}</div> : null}
      </div>
    </InZone>
  );
};

// ------------------------------------------------------------------ product

export const ProductCard: React.FC<Base & {name?: string; image?: string | null; detail?: string; price?: string; per?: string}> = ({box, dur, W, H, theme, name, image, detail, price, per}) => {
  const u = unit(W, H);
  if (!name && !image) return null;
  const imgH = image ? Math.max(120 * u, Math.min(box.h - ((name ? 110 : 40) + (price ? 90 : 0)) * u, 380 * u)) : 0;
  const nameSize = name ? fitSize(box.w * 0.8, name.length, 50 * u, 0.58) : 0;
  return (
    <InZone box={box} dur={dur} from="scale">
      <div style={{...cardStyle(theme, u), padding: 22 * u, display: 'flex', flexDirection: 'column', alignItems: 'center', maxWidth: box.w * 0.9}}>
        {image ? <Img src={staticFile(image)} style={{height: imgH, maxWidth: box.w * 0.8, objectFit: 'contain', borderRadius: (theme.radius - 8) * u}} /> : null}
        {name ? (
          <div style={{display: 'flex', alignItems: 'center', gap: 14 * u, marginTop: image ? 14 * u : 0, padding: image ? 0 : `${6 * u}px ${14 * u}px`}}>
            <div style={{width: 10 * u, height: nameSize * 0.9, borderRadius: 5 * u, background: theme.accent}} />
            <div style={{fontSize: nameSize, fontWeight: 900, fontFamily: DISPLAY, letterSpacing: -0.5 * u}}>{name}</div>
          </div>
        ) : null}
        {detail ? <div style={{fontSize: 28 * u, fontWeight: 600, color: muted(theme), marginTop: 6 * u}}>{detail}</div> : null}
        {price ? (
          <div style={{display: 'flex', alignItems: 'center', gap: 12 * u, marginTop: 12 * u}}>
            <TagIcon size={52 * u} color={theme.accent_text} bg={theme.accent} />
            <span style={{fontFamily: DISPLAY, fontSize: 64 * u, fontWeight: 900, lineHeight: 1, letterSpacing: -1.5 * u}}>{price}</span>
            {per ? <span style={{fontSize: 30 * u, fontWeight: 700, color: muted(theme)}}>{per}</span> : null}
          </div>
        ) : null}
      </div>
    </InZone>
  );
};

// ------------------------------------------------------------------ comparison

export const Comparison: React.FC<Base & {left: string; right: string; left_note?: string; right_note?: string}> = ({box, dur, W, H, theme, left, right, left_note, right_note}) => {
  const u = unit(W, H);
  const {frame} = useEnterExit(dur);
  const a = ease(frame, 0, 12);
  const b = ease(frame, 5, 17);
  const col = (text: string, note: string | undefined, p: number, dir: number) => (
    <div style={{...cardStyle(theme, u), flex: 1, padding: `${24 * u}px ${20 * u}px`, textAlign: 'center', opacity: p, transform: `translateX(${(1 - p) * 40 * dir}px)`}}>
      <div style={{fontSize: fitSize(box.w * 0.36, text.length, 46 * u), fontWeight: 900, lineHeight: 1.1}}>{text}</div>
      {note ? <div style={{fontSize: 26 * u, fontWeight: 600, color: muted(theme), marginTop: 6 * u}}>{note}</div> : null}
    </div>
  );
  return (
    <InZone box={box} dur={dur} from="up">
      <div style={{display: 'flex', alignItems: 'center', gap: 18 * u, width: box.w * 0.92, position: 'relative'}}>
        {col(left, left_note, a, -1)}
        {col(right, right_note, b, 1)}
        <div style={{position: 'absolute', left: '50%', top: '50%', transform: `translate(-50%,-50%) scale(${0.6 + 0.4 * b})`, width: 74 * u, height: 74 * u, borderRadius: 37 * u, background: theme.accent, color: theme.accent_text, fontWeight: 900, fontSize: 30 * u, display: 'flex', alignItems: 'center', justifyContent: 'center', fontFamily: DISPLAY, boxShadow: `0 ${6 * u}px ${18 * u}px rgba(0,0,0,0.3)`}}>VS</div>
      </div>
    </InZone>
  );
};

// ------------------------------------------------------------------ checklist

const Mark: React.FC<{ok: boolean; size: number; p: number; theme: Theme}> = ({ok, size, p, theme}) => {
  const len = 30;
  return (
    <div style={{width: size, height: size, borderRadius: size / 2, background: ok ? theme.accent : '#FF5A5F', display: 'flex', alignItems: 'center', justifyContent: 'center', flexShrink: 0, transform: `scale(${0.7 + 0.3 * p})`}}>
      <svg width={size * 0.6} height={size * 0.6} viewBox="0 0 24 24" fill="none">
        {ok ? (
          <path d="M4 12.5l5 5L20 6.5" stroke={theme.accent_text} strokeWidth={3.2} strokeLinecap="round" strokeLinejoin="round" strokeDasharray={len} strokeDashoffset={len * (1 - p)} />
        ) : (
          <path d="M6 6l12 12M18 6L6 18" stroke="#FFFFFF" strokeWidth={3.2} strokeLinecap="round" strokeDasharray={len} strokeDashoffset={len * (1 - p)} />
        )}
      </svg>
    </div>
  );
};

export const Checklist: React.FC<Base & {title?: string; items: {text: string; ok?: boolean}[]}> = ({box, dur, W, H, theme, title, items}) => {
  const u = unit(W, H);
  const {frame} = useEnterExit(dur);
  const rows = items.length + (title ? 1 : 0);
  const s = Math.min(1, box.h / (rows * 78 * u + 50 * u));
  return (
    <InZone box={box} dur={dur} from="up">
      <div style={{...cardStyle(theme, u), padding: `${24 * u * s}px ${32 * u * s}px`, minWidth: box.w * 0.6, maxWidth: box.w}}>
        {title ? <div style={{fontSize: 30 * u * s, fontWeight: 800, color: muted(theme), textTransform: 'uppercase', letterSpacing: 2 * u, marginBottom: 10 * u * s}}>{title}</div> : null}
        {items.map((it, i) => {
          const p = ease(frame, 4 + i * 7, 16 + i * 7);
          return (
            <div key={i} style={{display: 'flex', alignItems: 'center', gap: 18 * u * s, margin: `${10 * u * s}px 0`, opacity: Math.min(1, p * 1.5)}}>
              <Mark ok={it.ok !== false} size={52 * u * s} p={p} theme={theme} />
              <div style={{fontSize: 40 * u * s, fontWeight: 800, lineHeight: 1.15}}>{it.text}</div>
            </div>
          );
        })}
      </div>
    </InZone>
  );
};

// ------------------------------------------------------------------ call to action

export const CTA: React.FC<Base & {text: string}> = ({box, dur, W, H, theme, text}) => {
  const u = unit(W, H);
  return (
    <InZone box={box} dur={dur} align="bottom" from="up">
      <div style={{display: 'flex', alignItems: 'center', gap: 14 * u, background: theme.accent, color: theme.accent_text, padding: `${16 * u}px ${30 * u}px`, borderRadius: 999, fontWeight: 800, fontSize: 38 * u, fontFamily: FONT, boxShadow: `0 ${10 * u}px ${28 * u}px rgba(0,0,0,0.28)`}}>
        {text}
        <svg width={30 * u} height={30 * u} viewBox="0 0 24 24" fill="none">
          <path d="M5 12h13M13 6l6 6-6 6" stroke={theme.accent_text} strokeWidth={3} strokeLinecap="round" strokeLinejoin="round" />
        </svg>
      </div>
    </InZone>
  );
};

// ------------------------------------------------------------------ screenshots / screen recordings

export const Screenshot: React.FC<
  Base & {src: string; is_video?: boolean; trim_start?: number; caption?: string; annotations?: any[]}
> = ({zones, dur, W, H, theme, src, is_video, trim_start, caption, annotations}) => {
  const u = unit(W, H);
  const {frame, fps, enter, exit} = useEnterExit(dur, 10, 8);
  const v = Math.min(enter, exit);
  const safe = zones.safe as Box;
  const cap = zones.captions as Box;
  // Cutaway area: from the top safe edge down to just above the captions.
  const area = {x: safe.x, y: safe.y, w: safe.w, h: cap.y - safe.y - 30 * u};
  const zoom = interpolate(frame, [0, dur], [1, 1.04]);
  const media: React.CSSProperties = {maxWidth: area.w, maxHeight: area.h - (caption ? 70 * u : 0), objectFit: 'contain', borderRadius: 22 * u, display: 'block'};
  return (
    <AbsoluteFill>
      <AbsoluteFill style={{background: 'rgba(8,10,14,0.62)', opacity: v}} />
      <div style={{position: 'absolute', left: area.x, top: area.y, width: area.w, height: area.h, display: 'flex', flexDirection: 'column', alignItems: 'center', justifyContent: 'center'}}>
        <div style={{opacity: v, transform: `translateY(${(1 - enter) * 40}px) scale(${(0.94 + 0.06 * enter) * zoom})`, position: 'relative', border: `${5 * u}px solid #FFFFFF`, borderRadius: 26 * u, boxShadow: `0 ${24 * u}px ${60 * u}px rgba(0,0,0,0.45)`, overflow: 'hidden', background: '#000'}}>
          {is_video ? (
            <OffthreadVideo src={staticFile(src)} muted startFrom={Math.round((trim_start || 0) * fps)} style={media} />
          ) : (
            <Img src={staticFile(src)} style={media} />
          )}
          {(annotations || []).map((a, i) =>
            a.type === 'circle' ? (
              <CircleMark key={i} {...({} as Base)} theme={theme} dur={dur} W={W} H={H} box={{x: 0, y: 0, w: 0, h: 0}} zones={zones} x={a.x} y={a.y} w={a.w} h={a.h} relative />
            ) : (
              <ArrowMark key={i} {...({} as Base)} theme={theme} dur={dur} W={W} H={H} box={{x: 0, y: 0, w: 0, h: 0}} zones={zones} x={a.x} y={a.y} angle={a.angle} length={a.length} relative />
            )
          )}
        </div>
        {caption ? <div style={{marginTop: 16 * u, color: '#FFFFFF', fontFamily: FONT, fontWeight: 700, fontSize: 32 * u, opacity: v, textShadow: '0 2px 8px rgba(0,0,0,0.6)'}}>{caption}</div> : null}
      </div>
    </AbsoluteFill>
  );
};

export const BRoll: React.FC<Base & {src: string; is_video?: boolean; trim_start?: number}> = ({dur, src, is_video, trim_start}) => {
  const {frame, fps} = useEnterExit(dur);
  const fade = Math.min(ease(frame, 0, 6), interpolate(frame, [dur - 6, dur], [1, 0], {extrapolateLeft: 'clamp', extrapolateRight: 'clamp'}));
  const zoom = interpolate(frame, [0, dur], [1.0, 1.06]);
  const style: React.CSSProperties = {width: '100%', height: '100%', objectFit: 'cover', transform: `scale(${zoom})`};
  return (
    <AbsoluteFill style={{opacity: fade, backgroundColor: '#000'}}>
      {is_video ? <OffthreadVideo src={staticFile(src)} muted startFrom={Math.round((trim_start || 0) * fps)} style={style} /> : <Img src={staticFile(src)} style={style} />}
    </AbsoluteFill>
  );
};

// ------------------------------------------------------------------ progress, arrows, circles, charts

export const ProgressBar: React.FC<Base> = ({zones, dur, W, H, theme}) => {
  const u = unit(W, H);
  const {frame} = useEnterExit(dur);
  const safe = zones.safe as Box;
  const fadeIn = ease(frame, 0, 10);
  return (
    <div style={{position: 'absolute', left: safe.x, top: safe.y - 22 * u, width: safe.w, height: 6 * u, borderRadius: 3 * u, background: 'rgba(255,255,255,0.28)', opacity: 0.9 * fadeIn}}>
      <div style={{width: `${(frame / Math.max(dur - 1, 1)) * 100}%`, height: '100%', borderRadius: 3 * u, background: theme.accent}} />
    </div>
  );
};

export const ArrowMark: React.FC<Base & {x: number; y: number; angle?: number; length?: number; relative?: boolean}> = ({W, H, theme, x, y, angle = 135, length = 160, relative, dur}) => {
  const u = unit(W, H);
  const {frame, exit} = useEnterExit(dur);
  const p = ease(frame, 2, 14);
  const L = length * u;
  const len = L + 80;
  return (
    <svg style={{position: 'absolute', left: relative ? `${x * 100}%` : x, top: relative ? `${y * 100}%` : y, overflow: 'visible', opacity: exit}} width={1} height={1}>
      <g transform={`rotate(${angle})`}>
        <path d={`M ${-L} 0 L -8 0 M -34 -22 L -6 0 L -34 22`} stroke="rgba(0,0,0,0.35)" strokeWidth={16 * u} fill="none" strokeLinecap="round" strokeLinejoin="round" strokeDasharray={len} strokeDashoffset={len * (1 - p)} />
        <path d={`M ${-L} 0 L -8 0 M -34 -22 L -6 0 L -34 22`} stroke={theme.accent} strokeWidth={10 * u} fill="none" strokeLinecap="round" strokeLinejoin="round" strokeDasharray={len} strokeDashoffset={len * (1 - p)} />
      </g>
    </svg>
  );
};

export const CircleMark: React.FC<Base & {x: number; y: number; w: number; h: number; relative?: boolean}> = ({W, H, theme, x, y, w, h, relative, dur}) => {
  const u = unit(W, H);
  const {frame, exit} = useEnterExit(dur);
  const p = ease(frame, 2, 18);
  const C = 1000;
  return (
    <svg
      viewBox="0 0 100 100"
      preserveAspectRatio="none"
      style={{position: 'absolute', overflow: 'visible', opacity: exit, left: relative ? `${(x - w / 2) * 100}%` : x - w / 2, top: relative ? `${(y - h / 2) * 100}%` : y - h / 2, width: relative ? `${w * 100}%` : w, height: relative ? `${h * 100}%` : h}}
    >
      <ellipse cx="50" cy="50" rx="48" ry="46" transform="rotate(-4 50 50)" pathLength={C} fill="none" stroke={theme.accent} strokeWidth={4} vectorEffect="non-scaling-stroke" style={{strokeWidth: 9 * u}} strokeDasharray={C} strokeDashoffset={C * (1 - p)} strokeLinecap="round" />
    </svg>
  );
};

export const Chart: React.FC<Base & {title?: string; data: {label: string; value: number}[]; unit?: string; source?: string}> = ({box, dur, W, H, theme, title, data, unit: un = '', source}) => {
  const u = unit(W, H);
  const {frame} = useEnterExit(dur);
  if (!data || !data.length) return null;
  const max = Math.max(...data.map((d) => d.value));
  const s = Math.min(1, box.h / (data.length * 64 * u + 120 * u));
  return (
    <InZone box={box} dur={dur} from="up">
      <div style={{...cardStyle(theme, u), padding: `${22 * u * s}px ${30 * u * s}px`, width: box.w * 0.9}}>
        {title ? <div style={{fontSize: 32 * u * s, fontWeight: 800, marginBottom: 12 * u * s}}>{title}</div> : null}
        {data.map((d, i) => {
          const p = ease(frame, 4 + i * 4, 22 + i * 4);
          return (
            <div key={i} style={{display: 'flex', alignItems: 'center', gap: 14 * u, margin: `${10 * u * s}px 0`}}>
              <div style={{width: '28%', fontSize: 26 * u * s, fontWeight: 700, color: muted(theme), textAlign: 'right'}}>{d.label}</div>
              <div style={{flex: 1, height: 34 * u * s, background: theme.style === 'glass' ? 'rgba(255,255,255,0.1)' : 'rgba(0,0,0,0.06)', borderRadius: 8 * u}}>
                <div style={{width: `${(d.value / max) * 100 * p}%`, height: '100%', background: theme.accent, borderRadius: 8 * u}} />
              </div>
              <div style={{width: '18%', fontSize: 28 * u * s, fontWeight: 800}}>
                {d.value}
                {un}
              </div>
            </div>
          );
        })}
        {source ? <div style={{fontSize: 20 * u * s, color: muted(theme), marginTop: 8 * u}}>Source: {source}</div> : null}
      </div>
    </InZone>
  );
};
