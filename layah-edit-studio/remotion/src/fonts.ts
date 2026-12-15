import {continueRender, delayRender, staticFile} from 'remotion';

const FACES: [string, string, string][] = [
  ['Inter', 'Inter-Medium.otf', '500'],
  ['Inter', 'Inter-SemiBold.otf', '600'],
  ['Inter', 'Inter-Bold.otf', '700'],
  ['Inter', 'Inter-ExtraBold.otf', '800'],
  ['Inter', 'Inter-Black.otf', '900'],
  ['Inter Display', 'InterDisplay-ExtraBold.otf', '800'],
  ['Inter Display', 'InterDisplay-Black.otf', '900'],
];

let started = false;
export const loadFonts = () => {
  if (started || typeof document === 'undefined') return;
  started = true;
  const handle = delayRender('Loading fonts');
  Promise.all(
    FACES.map(([family, file, weight]) => {
      const f = new FontFace(family, `url(${staticFile('fonts/' + file)})`, {weight});
      return f.load().then((loaded) => {
        (document as any).fonts.add(loaded);
      });
    })
  )
    .catch((e) => console.error('Font load failed', e))
    .finally(() => continueRender(handle));
};

export const FONT = "'Inter', system-ui, sans-serif";
export const DISPLAY = "'Inter Display', 'Inter', system-ui, sans-serif";
