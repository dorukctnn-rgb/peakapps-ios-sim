// BodyArcade 15 s vertical UGC ad (Squat Flap), creator style: no music, native burned-in captions, a text-sticker hook,
// footage that keeps moving to the last frame with the CTA laid over it.
// Top: the real game captured from bodyarcade.com while the stock clip of the woman was its camera. Bottom: the same clip at the
// same moment. Both run on one clock, so what she does and what the bird does are what happened in the capture (edit.json).
// Where the camera clip starts over, the bottom shot changes framing (a creator's jump cut); the game keeps running.
import React from 'react';
import {AbsoluteFill, Img, OffthreadVideo, Sequence, interpolate, spring, staticFile, useCurrentFrame, useVideoConfig} from 'remotion';
import {loadFont} from '@remotion/google-fonts/Inter';
import edit from './edit.json';

// One font on every machine (local and the cloud renderer): Inter, heavy weights for creator-style captions.
const {fontFamily: INTER} = loadFont('normal', {weights: ['800', '900'], subsets: ['latin']});
const SYS = `${INTER}, "Segoe UI", -apple-system, Roboto, Arial, sans-serif`;
const BG = '#050505';
const LIME = '#D7FF1F';

export const GAME_Y = 112;
export const GAME_H = 608;
export const PERSON_Y = 720;

type Cap = {from: number; to: number; text: string; hi?: string[]};

const words = (c: Cap) =>
  c.text.split(' ').map((w, i) => {
    const bare = w.replace(/[^\w.]/g, '').toLowerCase();
    const hot = (c.hi ?? []).some((h) => h.toLowerCase() === bare);
    return (
      <span key={i} style={{color: hot ? LIME : '#FFFFFF', display: 'inline-block', margin: '0 0.17em'}}>
        {w}
      </span>
    );
  });

// TikTok-like caption: heavy white sans, thick black outline, key word in the brand lime, pops in per phrase.
const Caption: React.FC<{c: Cap}> = ({c}) => {
  const frame = useCurrentFrame();
  const {fps} = useVideoConfig();
  const pop = spring({frame, fps, config: {damping: 14, stiffness: 320, mass: 0.5}});
  return (
    <div style={{position: 'absolute', left: 70, right: 70, top: edit.captionY, display: 'flex', justifyContent: 'center'}}>
      <div
        style={{
          transform: `scale(${0.86 + 0.14 * pop})`,
          fontFamily: SYS,
          fontWeight: 900,
          fontSize: 70,
          lineHeight: 1.08,
          textAlign: 'center',
          WebkitTextStroke: '14px #000',
          paintOrder: 'stroke fill',
          textShadow: '0 4px 14px rgba(0,0,0,0.45)',
          letterSpacing: -0.5,
        }}
      >
        {words(c)}
      </div>
    </div>
  );
};

// The hook as a native text sticker (white box, black text), the way creators title a clip.
const Sticker: React.FC<{text: string}> = ({text}) => {
  const frame = useCurrentFrame();
  const {fps} = useVideoConfig();
  const s = spring({frame, fps, config: {damping: 12, stiffness: 260, mass: 0.5}});
  return (
    <div style={{position: 'absolute', top: edit.stickerY, left: 0, right: 0, display: 'flex', justifyContent: 'center'}}>
      <div
        style={{
          transform: `scale(${0.8 + 0.2 * s}) rotate(-1.5deg)`,
          background: '#FFFFFF',
          color: '#000',
          borderRadius: 14,
          padding: '12px 26px 14px',
          fontFamily: SYS,
          fontWeight: 800,
          fontSize: 58,
          boxShadow: '0 6px 20px rgba(0,0,0,0.35)',
        }}
      >
        {text}
      </div>
    </div>
  );
};

// Last seconds: the footage keeps playing under a dark veil; the real logo, the CTA button in the site's style and the address.
const Cta: React.FC = () => {
  const frame = useCurrentFrame();
  const {fps} = useVideoConfig();
  const veil = interpolate(frame, [0, 8], [0, 0.72], {extrapolateRight: 'clamp'});
  const a = spring({frame: frame - 2, fps, config: {damping: 16, stiffness: 180}});
  const b = spring({frame: frame - 8, fps, config: {damping: 13, stiffness: 220}});
  const c = spring({frame: frame - 12, fps, config: {damping: 16, stiffness: 180}});
  return (
    <AbsoluteFill>
      <AbsoluteFill style={{background: BG, opacity: veil}} />
      <div style={{position: 'absolute', top: 560, left: 0, right: 0, display: 'flex', justifyContent: 'center', opacity: a, transform: `translateY(${(1 - a) * 20}px)`}}>
        <Img src={staticFile('ugc-ba/logo-dark.svg')} style={{width: 760, height: 'auto'}} />
      </div>
      <div style={{position: 'absolute', top: 820, left: 0, right: 0, display: 'flex', justifyContent: 'center'}}>
        <div style={{opacity: b, transform: `scale(${0.9 + 0.1 * b})`, background: LIME, color: BG, borderRadius: 14, padding: '24px 60px', fontFamily: SYS, fontWeight: 800, fontSize: 64, letterSpacing: 1.5, display: 'flex', alignItems: 'center', gap: 20}}>
          <svg width="40" height="44" viewBox="0 0 40 44" aria-hidden="true"><path d="M4 3 L37 22 L4 41 Z" fill={BG} /></svg>PLAY FREE
        </div>
      </div>
      <div style={{position: 'absolute', top: 1010, left: 0, right: 0, textAlign: 'center', opacity: c, transform: `translateY(${(1 - c) * 14}px)`, fontFamily: SYS, fontWeight: 800, fontSize: 76, color: '#FFFFFF'}}>
        BodyArcade.com
      </div>
    </AbsoluteFill>
  );
};

export const Ugc15: React.FC = () => {
  const {fps} = useVideoConfig();
  const frame = useCurrentFrame();
  const gameStart = Math.round(edit.gameStartSec * fps);
  const personStart = Math.round(edit.personStartSec * fps);
  const ctaFrom = Math.round(edit.ctaSec * fps);
  // handheld feel on the person shot: a slow push and a tiny drift (phone on a shelf, not a tripod-locked studio plate)
  const pt = edit.personStartSec + frame / fps - edit.holdSec;                 // time inside the looped part of person.mp4
  const loop = pt < 0 ? 0 : Math.floor(pt / edit.loopSec);
  const push = (loop % 2 === 1 ? 1.09 : 1.0) * interpolate(frame, [0, 450], [1.0, 1.03]);
  const dx = Math.sin(frame / 37) * 3;
  const dy = Math.cos(frame / 53) * 2;
  return (
    <AbsoluteFill style={{background: BG}}>
      <div style={{position: 'absolute', top: PERSON_Y, left: 0, width: 1080, height: 1200, overflow: 'hidden'}}>
        <OffthreadVideo src={staticFile(edit.person)} startFrom={personStart} muted style={{width: 1080, height: 1200, transform: `translate(${dx}px, ${dy}px) scale(${push})`, transformOrigin: '50% 30%'}} />
      </div>
      <div style={{position: 'absolute', top: GAME_Y, left: 0, width: 1080, height: GAME_H, overflow: 'hidden', background: '#000'}}>
        <OffthreadVideo src={staticFile(edit.game)} startFrom={gameStart} muted style={{width: 1080, height: GAME_H}} />
      </div>
      <Sequence from={0} durationInFrames={Math.round(edit.stickerTo * fps)}>
        <Sticker text={edit.sticker} />
      </Sequence>
      {(edit.captions as Cap[]).map((c, i) => (
        <Sequence key={i} from={Math.round(c.from * fps)} durationInFrames={Math.max(1, Math.round((c.to - c.from) * fps))}>
          <Caption c={c} />
        </Sequence>
      ))}
      <Sequence from={ctaFrom}>
        <Cta />
      </Sequence>
    </AbsoluteFill>
  );
};
