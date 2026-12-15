import React from 'react';
import {AbsoluteFill, Sequence} from 'remotion';
import {loadFonts} from './fonts';
import {Box, Graphic, OverlayProps} from './types';
import {
  ArrowMark,
  BRoll,
  Callout,
  Chart,
  Checklist,
  CircleMark,
  Comparison,
  CTA,
  HookTitle,
  LowerThird,
  PriceTag,
  ProductCard,
  ProgressBar,
  Screenshot,
  StatCallout,
  StepCard,
} from './graphics/Graphics';

const REGISTRY: Record<string, React.FC<any>> = {
  hook_title: HookTitle,
  lower_third: LowerThird,
  callout: Callout,
  price: PriceTag,
  steps: StepCard,
  stat: StatCallout,
  product: ProductCard,
  comparison: Comparison,
  checklist: Checklist,
  cta: CTA,
  screenshot: Screenshot,
  broll: BRoll,
  progress: ProgressBar,
  arrow: ArrowMark,
  circle: CircleMark,
  chart: Chart,
};

export const Overlay: React.FC<OverlayProps> = (p) => {
  loadFonts();
  const graphics = p.graphics.filter((g) => g.enabled !== false && REGISTRY[g.type]);
  return (
    <AbsoluteFill style={{backgroundColor: 'transparent'}}>
      {graphics.map((g: Graphic) => {
        const from = Math.max(0, Math.round(g.start * p.fps));
        const dur = Math.max(1, Math.round((g.end - g.start) * p.fps));
        const Comp = REGISTRY[g.type];
        const box: Box =
          g.zone === 'custom' && g.props.box
            ? g.props.box
            : (p.zones[g.zone] as Box) || (p.zones.middle as Box);
        return (
          <Sequence key={g.id} from={from} durationInFrames={dur} layout="none">
            <Comp {...g.props} box={box} zones={p.zones} theme={p.theme} dur={dur} W={p.width} H={p.height} />
          </Sequence>
        );
      })}
    </AbsoluteFill>
  );
};
