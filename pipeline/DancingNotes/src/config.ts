import settings from './settings.json';
export const RENDER = settings.render;
export const FPS = settings.render.fps;
export const INTRO_FRAMES = settings.render.introFrames;
// 入场动画时长（秒）。与 INTRO_FRAMES 无关：后者只负责渲染时间轴的前置偏移。
export const ENTRY_SECONDS = settings.style.entrySeconds;
export const SCORE_SCALE = settings.render.scoreScale;
export const STYLE = settings.style;
export const NOTE_RING = settings.style.noteRing;
export const PERFORMER = settings.style.performer;
export const TRAIL = settings.style.trail;
export const CAMERA = settings.style.camera;
export const POST = settings.style.postprocessing;
export const LIGHTING = settings.style.lighting;
export const SCENE = settings.style.scene;
export const ACCENT = settings.style.accent;
export const SCORE = settings.style.score;
