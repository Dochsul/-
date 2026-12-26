"""Озвучка Qwen3-TTS VoiceDesign (Apache 2.0), CPU. Запуск из папки проекта.
Пишет build/voice.wav и build/timing.json. Голос синтетический, не клон."""
import json, os, subprocess
import torch, soundfile as sf
from qwen_tts import Qwen3TTSModel
os.makedirs('build', exist_ok=True)
sc = json.load(open('script.json'))
torch.manual_seed(sc.get('seed', 11))
m = None
# все фразы одним запросом по очереди с одним seed, чтобы голос не «гулял»
segs, t = [], 0.15
for s in sc['segments']:
    raw, p = f"build/{s['id']}.raw.wav", f"build/{s['id']}.wav"
    # уже сгенерированная фраза не пересоздаётся; после правки текста удалите её .raw.wav
    if not os.path.exists(raw):
        m = m or Qwen3TTSModel.from_pretrained('Qwen/Qwen3-TTS-12Hz-1.7B-VoiceDesign', device_map='cpu', dtype=torch.float32)
        torch.manual_seed(sc.get('seed', 11))
        w, sr = m.generate_voice_design(text=s.get('spoken', s['text']), language='Russian', instruct=sc['voice'])
        sf.write(raw, w[0], sr)
    subprocess.run(['ffmpeg', '-y', '-v', 'error', '-i', raw, '-af',
        'silenceremove=start_periods=1:start_threshold=-45dB,areverse,silenceremove=start_periods=1:start_threshold=-45dB,areverse,atempo=%s' % sc.get('tempo', 1.0), p], check=True)
    d = sf.info(p).duration
    segs.append({**s, 'start': round(t, 3), 'end': round(t + d, 3)})
    t += d + sc.get('gap', 0.15)
    print(s['id'], round(d, 2), flush=True)
total = round(t + 0.2, 3)
json.dump({'duration': total, 'segments': segs, 'credit': sc.get('credit', '')}, open('build/timing.json', 'w'), ensure_ascii=False, indent=1)
inp, flt = [], ''
for i, s in enumerate(segs):
    inp += ['-i', f"build/{s['id']}.wav"]
    flt += f"[{i}]adelay={int(s['start']*1000)}:all=1[a{i}];"
flt += ''.join(f'[a{i}]' for i in range(len(segs))) + f"amix=inputs={len(segs)}:normalize=0,apad,atrim=0:{total},loudnorm=I=-16:TP=-1.5:LRA=11,aresample=48000[out]"
subprocess.run(['ffmpeg', '-y', '-v', 'error', *inp, '-filter_complex', flt, '-map', '[out]', 'build/voice.wav'], check=True)
print('duration', total)
