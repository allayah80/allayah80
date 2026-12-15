import {interpolate, spring, useCurrentFrame, useVideoConfig, Easing} from 'remotion';

/** Smooth, restrained entrance/exit used by every graphic (no bouncing). */
export const useEnterExit = (durationInFrames: number, enterFrames = 12, exitFrames = 9) => {
  const frame = useCurrentFrame();
  const {fps} = useVideoConfig();
  const enter = spring({frame, fps, durationInFrames: enterFrames, config: {damping: 200, mass: 0.7}});
  const exit = interpolate(frame, [durationInFrames - exitFrames, durationInFrames], [1, 0], {
    extrapolateLeft: 'clamp',
    extrapolateRight: 'clamp',
    easing: Easing.in(Easing.cubic),
  });
  return {frame, fps, enter, exit, visible: Math.min(enter, exit)};
};

export const ease = (frame: number, from: number, to: number, a = 0, b = 1) =>
  interpolate(frame, [from, to], [a, b], {
    extrapolateLeft: 'clamp',
    extrapolateRight: 'clamp',
    easing: Easing.out(Easing.cubic),
  });

/** Font size that fits `chars` characters per line into `width` pixels. */
export const fitSize = (width: number, chars: number, max: number, ratio = 0.56) =>
  Math.max(22, Math.min(max, Math.floor(width / Math.max(chars, 1) / ratio)));

/** Split text into up to `maxLines` balanced lines. */
export const balanceLines = (text: string, maxLines: number, targetChars: number): string[] => {
  const words = text.split(/\s+/).filter(Boolean);
  const total = text.length;
  const lines = Math.min(maxLines, Math.max(1, Math.ceil(total / targetChars)));
  const per = total / lines;
  const out: string[] = [];
  let cur = '';
  for (const w of words) {
    if (cur && (cur + ' ' + w).length > per + 3 && out.length < lines - 1) {
      out.push(cur);
      cur = w;
    } else cur = cur ? cur + ' ' + w : w;
  }
  if (cur) out.push(cur);
  return out;
};
