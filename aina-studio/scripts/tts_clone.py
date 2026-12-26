"""Озвучка клоном голоса пользователя: Qwen3-TTS 1.7B Base (Apache 2.0), локально на CPU. Запуск из папки проекта.
Только собственный голос пользователя с его согласия. Образец и результат лежат в build/ (не в git).
build/clone/ref.wav + build/clone/ref.txt → build/clone/<id>_<seed>.wav. Аргументы: seed [id ...]"""
import json, sys, time
import torch, soundfile as sf
from qwen_tts import Qwen3TTSModel
seed = int(sys.argv[1]); ids = sys.argv[2:]
sc = json.load(open('script.json'))
m = Qwen3TTSModel.from_pretrained('Qwen/Qwen3-TTS-12Hz-1.7B-Base', device_map='cpu', dtype=torch.float32)
prompt = m.create_voice_clone_prompt(ref_audio='build/clone/ref.wav', ref_text=open('build/clone/ref.txt').read().strip())
emb = lambda p: p[0].ref_spk_embedding.flatten().float()
for s in sc['segments']:
    if ids and s['id'] not in ids: continue
    t = time.time(); torch.manual_seed(seed); f = f"build/clone/{s['id']}_{seed}.wav"
    w, sr = m.generate_voice_clone(text=s.get('spoken', s['text']), language='Russian', voice_clone_prompt=prompt)
    sf.write(f, w[0], sr)
    sim = torch.cosine_similarity(emb(prompt), emb(m.create_voice_clone_prompt(ref_audio=f, x_vector_only_mode=True)), dim=0).item()
    print('OK', s['id'], round(len(w[0]) / sr, 2), 'сходство', round(sim, 3), f'{time.time()-t:.0f}s', flush=True)
print('DONE', flush=True)
