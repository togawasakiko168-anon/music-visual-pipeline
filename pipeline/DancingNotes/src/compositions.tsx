import React from 'react';
import {Composition} from 'remotion';
import {MusicScoreVisualizer} from './MusicScoreVisualizer';
import data from './score-data.json';
import {FPS, INTRO_FRAMES, RENDER} from './config';
export const Root: React.FC = () => (
  <Composition id="MusicScoreVisualizer" component={MusicScoreVisualizer}
    width={RENDER.width} height={RENDER.height} fps={FPS}
    durationInFrames={Math.ceil(data.musicDuration*FPS)+INTRO_FRAMES} />
);
