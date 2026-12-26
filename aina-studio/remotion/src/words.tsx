import React from 'react';
import {AbsoluteFill, Audio, Easing, Img, interpolate, staticFile, useCurrentFrame, useVideoConfig} from 'remotion';

export type Cue = {word: string; start: number; end: number};
export type Card = {icon: 'tube' | 'drop' | 'ear'; angle?: number; title: string; sub: string; start: number; end: number; slot: number};
export type WordsProps = {duration: number; frameCount: number; watermark: string; note: string; cues: Cue[]; cards: Card[]};

const clamp = {extrapolateLeft: 'clamp', extrapolateRight: 'clamp'} as const;

const Frames: React.FC<{frameCount: number}> = ({frameCount}) => {
  const f = Math.min(useCurrentFrame(), frameCount - 1);
  return <Img src={staticFile(`frames/${String(f).padStart(5, '0')}.png`)} style={{width: '100%', height: '100%', objectFit: 'cover'}} />;
};

// Слово появляется в кадр начала слова в озвучке, не раньше.
const Word: React.FC<{cue: Cue}> = ({cue}) => {
  const frame = useCurrentFrame();
  const {fps} = useVideoConfig();
  const a = Math.ceil(cue.start * fps);
  const b = Math.round(cue.end * fps);
  if (frame < a || frame >= b) return null;
  return (
    <div style={{position: 'absolute', top: 1130, left: 0, right: 0, display: 'flex', justifyContent: 'center'}}>
      <div
        style={{
          background: 'rgba(5,8,10,.94)', color: 'white', borderRadius: 34, padding: '20px 50px 26px', fontWeight: 800, lineHeight: 1.1,
          fontSize: cue.word.length > 11 ? 88 : 122, letterSpacing: 1, boxShadow: '0 18px 60px rgba(0,0,0,.5)',
          opacity: interpolate(frame, [a, a + 3, b - 5, b], [0.4, 1, 1, 0], clamp),
          scale: String(interpolate(frame, [a, a + 9], [0.86, 1], {...clamp, easing: Easing.out(Easing.back(1.8))})),
        }}
      >
        {cue.word}
      </div>
    </div>
  );
};

const stroke = {fill: 'none', stroke: '#0d4a4c', strokeWidth: 5, strokeLinecap: 'round', strokeLinejoin: 'round'} as const;

const Icon: React.FC<{card: Card}> = ({card}) => {
  if (card.icon === 'tube') {
    const angle = card.angle ?? 0;
    const len = angle > 20 ? 78 : 58;
    return (
      <svg viewBox="0 0 100 100" width={86} height={86} style={{flexShrink: 0}}>
        <line x1={8} y1={80} x2={92} y2={80} stroke="#d9a441" strokeWidth={4} strokeDasharray="7 7" />
        <g transform={`rotate(${-angle} 10 80)`}>
          <path d={`M10 66 C30 74 45 75 ${len} 72 M10 94 C30 86 45 85 ${len} 88`} {...stroke} />
          <circle cx={len + 9} cy={80} r={9} fill="#e79a86" stroke="#0d4a4c" strokeWidth={4} />
        </g>
      </svg>
    );
  }
  if (card.icon === 'drop')
    return (
      <svg viewBox="0 0 100 100" width={86} height={86} style={{flexShrink: 0}}>
        <path d="M50 10 C66 36 78 50 78 65 A28 28 0 0 1 22 65 C22 50 34 36 50 10Z" {...stroke} fill="#fbf3e2" />
        <path d="M36 66 A14 14 0 0 0 50 80" {...stroke} stroke="#d9a441" />
      </svg>
    );
  return (
    <svg viewBox="0 0 100 100" width={86} height={86} style={{flexShrink: 0}}>
      <path d="M30 42 C26 14 76 8 78 42 C80 62 60 62 58 78 C56 94 34 94 34 78" {...stroke} fill="#f6d3c6" />
      <path d="M42 44 C42 28 64 28 64 44 C64 54 50 52 52 66" {...stroke} stroke="#d9a441" />
    </svg>
  );
};

const QuizCard: React.FC<{card: Card}> = ({card}) => {
  const frame = useCurrentFrame();
  const {fps} = useVideoConfig();
  const a = Math.ceil(card.start * fps);
  const b = Math.round(card.end * fps);
  if (frame < a || frame >= b) return null;
  return (
    <div
      style={{
        position: 'absolute', right: 54, bottom: 210 + card.slot * 142, width: 400, height: 124, borderRadius: 26, background: 'white', color: '#0b2b2d',
        display: 'flex', alignItems: 'center', gap: 18, padding: '0 20px', boxSizing: 'border-box', boxShadow: '0 14px 40px rgba(0,0,0,.45)',
        opacity: interpolate(frame, [a, a + 6, b - 5, b], [0, 1, 1, 0], clamp),
        translate: `${interpolate(frame, [a, a + 12], [120, 0], {...clamp, easing: Easing.out(Easing.cubic)})}px 0px`,
      }}
    >
      <Icon card={card} />
      <div>
        <div style={{fontSize: 34, fontWeight: 700, whiteSpace: 'nowrap'}}>{card.title}</div>
        <div style={{fontSize: 27, opacity: 0.75, whiteSpace: 'nowrap'}}>{card.sub}</div>
      </div>
      <div
        style={{
          position: 'absolute', right: -16, top: -18, width: 56, height: 56, borderRadius: 28, background: '#1fa463', display: 'flex', alignItems: 'center', justifyContent: 'center',
          scale: String(interpolate(frame, [a + 12, a + 22], [0, 1], {...clamp, easing: Easing.out(Easing.back(2))})),
        }}
      >
        <svg viewBox="0 0 24 24" width={36} height={36}>
          <path d="M5 13l4.5 4.5L19 7.5" fill="none" stroke="white" strokeWidth={3.4} strokeLinecap="round" strokeLinejoin="round" />
        </svg>
      </div>
    </div>
  );
};

export const Words: React.FC<WordsProps> = ({frameCount, watermark, note, cues, cards}) => (
  <AbsoluteFill style={{backgroundColor: '#03100f', fontFamily: 'Noto Sans, sans-serif', color: 'white'}}>
    <Frames frameCount={frameCount} />
    <AbsoluteFill style={{background: 'radial-gradient(ellipse at 50% 45%, transparent 55%, rgba(0,14,16,.62) 100%), linear-gradient(transparent 82%, rgba(0,10,12,.72))'}} />
    {cards.map((c) => <QuizCard key={c.title} card={c} />)}
    {cues.map((c) => <Word key={c.word} cue={c} />)}
    <div style={{position: 'absolute', bottom: 104, left: 0, right: 0, textAlign: 'center', fontFamily: 'Noto Serif, serif', fontSize: 40, letterSpacing: 7, opacity: 0.92, textShadow: '0 2px 10px #000'}}>{watermark}</div>
    <div style={{position: 'absolute', bottom: 62, left: 0, right: 0, textAlign: 'center', fontSize: 23, opacity: 0.6}}>{note}</div>
    <Audio src={staticFile('voice.wav')} />
  </AbsoluteFill>
);
