import json,wave,subprocess
from piper import PiperVoice, SynthesisConfig
from faster_whisper import WhisperModel
v=PiperVoice.load('/opt/aina-models/ru_RU-irina-medium.onnx')
import os
os.makedirs('build',exist_ok=True)
sc=json.load(open('script.json'))
segs=[];t=0.25;parts=[]
for i,s in enumerate(sc['segments']):
    p=f"build/{s['id']}.wav"
    with wave.open(p,'wb') as w: v.synthesize_wav(s['text'],w,syn_config=SynthesisConfig(length_scale=sc.get('length_scale',1.0)))
    with wave.open(p) as w: d=w.getnframes()/w.getframerate()
    segs.append({**s,'start':round(t,3),'end':round(t+d,3)});t+=d+0.2
json.dump({'duration':round(t+0.4,3),'segments':segs},open('build/timing.json','w'),ensure_ascii=False,indent=1)
inp=[];flt=''
for i,s in enumerate(segs):
    inp+=['-i',f"build/{s['id']}.wav"];flt+=f"[{i}]adelay={int(s['start']*1000)}:all=1[a{i}];"
flt+=''.join(f'[a{i}]' for i in range(len(segs)))+f"amix=inputs={len(segs)}:normalize=0,apad,atrim=0:{t+0.4},loudnorm=I=-16:TP=-1.5:LRA=11,aresample=48000[out]"
subprocess.run(['ffmpeg','-y','-v','error',*inp,'-filter_complex',flt,'-map','[out]','build/voice.wav'],check=True)
m=WhisperModel('small',device='cpu',compute_type='int8',download_root='/opt/aina-models')
words=[{'w':w.word.strip(),'start':round(w.start,2),'end':round(w.end,2)} for s in m.transcribe('build/voice.wav',language='ru',word_timestamps=True)[0] for w in s.words]
json.dump(words,open('build/words.json','w'),ensure_ascii=False)
print(json.load(open('build/timing.json')));print(' '.join(f"{w['w']}@{w['start']}" for w in words))
