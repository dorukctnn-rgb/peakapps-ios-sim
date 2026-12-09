// Own entry point so the shared src/Root.tsx of the studio is not touched: npx remotion render src/ugc-ba/index.ts ba-ugc-15 out.mp4
import {registerRoot} from 'remotion';
import {UgcRoot} from './Root';

registerRoot(UgcRoot);
