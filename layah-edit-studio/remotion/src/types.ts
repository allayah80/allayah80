export type Box = {x: number; y: number; w: number; h: number};

export type Theme = {
  accent: string;
  accent_text: string;
  card_bg: string;
  card_text: string;
  card_muted: string;
  radius: number;
  style: 'solid' | 'glass' | 'minimal';
};

export type Graphic = {
  id: string;
  type: string;
  start: number; // seconds on the edited timeline
  end: number;
  zone: 'top' | 'middle' | 'full' | 'edge' | 'custom';
  enabled?: boolean;
  props: Record<string, any>;
};

export type OverlayProps = {
  width: number;
  height: number;
  fps: number;
  duration: number;
  theme: Theme;
  zones: Record<string, Box & Record<string, any>>;
  graphics: Graphic[];
};
