import React from 'react';
import {AbsoluteFill, Audio, Composition, Img, interpolate, registerRoot, staticFile, useCurrentFrame} from 'remotion';
import {Words, WordsProps} from './words';

type Seg = {id: string; text: string; subtitle?: string; legend?: string; start: number; end: number; words?: {start: number; end: number}[]};
type Props = {duration: number; segments: Seg[]; disclaimer: string; frameCount: number; credit?: string};
const FPS = 30;

// Фраза делится на строки; время строки пропорционально числу букв внутри фразы.
const chunks = (s: Seg) => {
  const words = (s.subtitle ?? s.text).split(' ');
  const out: string[] = [];
  let cur = '';
  for (const w of words) {
    if (cur && (cur + ' ' + w).length > 26) {
      out.push(cur);
      cur = w;
    } else cur = cur ? cur + ' ' + w : w;
  }
  if (cur) out.push(cur);
  // если есть метки WhisperX, строка начинается и заканчивается вместе со своими словами
  if (s.words && s.words.length === words.length) {
    let i = 0;
    return out.map((text) => {
      const n = text.split(' ').length;
      const c = {text, start: s.words![i].start, end: s.words![i + n - 1].end};
      i += n;
      return c;
    });
  }
  const total = out.join('').length;
  let t = s.start;
  return out.map((text) => {
    const d = ((s.end - s.start) * text.length) / total;
    const c = {text, start: t, end: t + d};
    t += d;
    return c;
  });
};

const Video: React.FC<Props> = ({segments, disclaimer, frameCount, credit}) => {
  const f = useCurrentFrame();
  const t = f / FPS;
  const cue = segments.flatMap(chunks).find((c) => t >= c.start - 0.05 && t < c.end + 0.1);
  // короткое затемнение на смысловых склейках
  const cuts = segments.slice(1).map((s) => Math.round((s.start - 0.1) * FPS));
  const dip = Math.max(0, ...cuts.map((c) => interpolate(Math.abs(f - c), [0, 5], [0.85, 0], {extrapolateRight: 'clamp'})));
  return (
    <AbsoluteFill style={{backgroundColor: '#04060c', fontFamily: 'Noto Sans, sans-serif', color: 'white'}}>
      <Img src={staticFile(`frames/${String(Math.min(f, frameCount - 1)).padStart(5, '0')}.png`)}
        style={{width: '100%', height: '100%', filter: 'contrast(1.06) saturate(1.08)'}} />
      <AbsoluteFill style={{background: 'radial-gradient(ellipse at center, transparent 55%, rgba(0,0,0,.55) 100%)'}} />
      <AbsoluteFill style={{backgroundColor: 'black', opacity: dip}} />
      <div style={{position: 'absolute', top: 90, left: 70, fontSize: 40, fontWeight: 700, letterSpacing: 2, textShadow: '0 2px 8px #000'}}>
        AINA <span style={{color: '#7fd8b0', fontWeight: 400}}>Evidence</span>
      </div>
      {cue ? (
        <div style={{position: 'absolute', bottom: 330, left: 70, right: 70, textAlign: 'center'}}>
          <span style={{fontSize: 58, fontWeight: 700, lineHeight: 1.45, background: 'rgba(4,8,16,.72)', borderRadius: 16, padding: '10px 26px', boxDecorationBreak: 'clone'}}>{cue.text}</span>
        </div>
      ) : null}
      <div style={{position: 'absolute', top: 160, left: 70, right: 70, fontSize: 30, opacity: 0.85, textShadow: '0 2px 8px #000'}}>
        {segments.filter((s) => t >= s.start - 0.1).pop()?.legend}
      </div>
      <div style={{position: 'absolute', bottom: 70, left: 70, right: 70, textAlign: 'center', fontSize: 24, opacity: 0.6}}>{credit}</div>
      <div style={{position: 'absolute', bottom: 120, left: 70, right: 70, textAlign: 'center', fontSize: 30, opacity: 0.75}}>{disclaimer}</div>
      <Audio src={staticFile('voice.wav')} />
    </AbsoluteFill>
  );
};

const Root = () => (
  <>
    <Composition id="aina" component={Video} width={1080} height={1920} fps={FPS} durationInFrames={1}
      defaultProps={{duration: 1, segments: [], disclaimer: '', frameCount: 1} as Props}
      calculateMetadata={({props}) => ({durationInFrames: Math.round(props.duration * FPS)})} />
    <Composition id="words" component={Words} width={1080} height={1920} fps={FPS} durationInFrames={1}
      defaultProps={{duration: 1, frameCount: 1, watermark: '', note: '', cues: [], cards: []} as WordsProps}
      calculateMetadata={({props}) => ({durationInFrames: Math.round(props.duration * FPS)})} />
  </>
);
registerRoot(Root);
