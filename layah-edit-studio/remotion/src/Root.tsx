import React from 'react';
import {Composition} from 'remotion';
import {Overlay} from './Overlay';
import {OverlayProps} from './types';

const demo: OverlayProps = {
  width: 1080,
  height: 1920,
  fps: 30,
  duration: 8,
  theme: {accent: '#FFC93C', accent_text: '#1E1600', card_bg: '#FFFFFF', card_text: '#111111', card_muted: '#5B6270', radius: 26, style: 'solid'},
  zones: {
    safe: {x: 60, y: 220, w: 870, h: 1220},
    top: {x: 60, y: 220, w: 870, h: 200},
    middle: {x: 60, y: 930, w: 870, h: 300},
    captions: {x: 70, y: 1250, w: 850, h: 190},
    face: {x: 300, y: 300, w: 480, h: 600},
    full: {x: 0, y: 0, w: 1080, h: 1920},
  },
  graphics: [
    {id: 'g1', type: 'hook_title', start: 0, end: 2.6, zone: 'top', props: {text: 'This free app cuts my editing time in half'}},
    {id: 'g2', type: 'price', start: 3, end: 5.5, zone: 'middle', props: {amount: '$49', per: '/year', label: 'Pro version'}},
    {id: 'g3', type: 'steps', start: 5.6, end: 8, zone: 'middle', props: {number: 1, total: 3, text: 'Import your clip'}},
    {id: 'g4', type: 'progress', start: 0, end: 8, zone: 'edge', props: {}},
  ],
};

export const RemotionRoot: React.FC = () => (
  <Composition
    id="Overlay"
    component={Overlay as any}
    defaultProps={demo}
    width={1080}
    height={1920}
    fps={30}
    durationInFrames={240}
    calculateMetadata={({props}) => {
      const p = props as unknown as OverlayProps;
      return {
        width: p.width,
        height: p.height,
        fps: p.fps,
        durationInFrames: Math.max(1, Math.round(p.duration * p.fps)),
      };
    }}
  />
);
