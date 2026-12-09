import React from 'react';
import {Composition} from 'remotion';
import {Ugc15} from './Ugc15';

export const UgcRoot: React.FC = () => (
  <Composition id="ba-ugc-15" component={Ugc15} durationInFrames={450} fps={30} width={1080} height={1920} />
);
