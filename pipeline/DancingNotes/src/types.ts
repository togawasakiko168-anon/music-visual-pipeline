import type {Activation} from './performance';
export type ScoreData = {
  title: string;
  subtitle: string;
  composer: string;
  svgPath: string;
  audioPath: string;
  width: number;
  height: number;
  musicDuration: number;
  events: Activation[];
  activations: Activation[];
  // Seconds before intro offset; x/y are SVG coordinates, not world coordinates.
  camera: {time: number; x: number; y: number}[];
  // Optional blank paper extension (SVG units) past the last measure. A single-line
  // score is a scroll: when the camera holds on the last bar the strip ends and the
  // frame shows void. 0/undefined keeps the old scene exactly as it was.
  paperTail?: number;
};
