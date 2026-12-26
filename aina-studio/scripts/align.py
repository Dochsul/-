"""Принудительное выравнивание известного сценария по озвучке (WhisperX, BSD-2; модель ru wav2vec2, Apache 2.0).
Запуск из папки проекта: /opt/aina-align/bin/python ../../scripts/align.py
Пишет build/words.json: слова сценария с точными start/end."""
import json
import whisperx

T = json.load(open('build/timing.json'))
audio = whisperx.load_audio('build/voice.wav')
model, meta = whisperx.load_align_model(language_code='ru', device='cpu')
segments = [{'text': s.get('spoken', s['text']), 'start': s['start'], 'end': s['end']} for s in T['segments']]
res = whisperx.align(segments, model, meta, audio, 'cpu', return_char_alignments=False)
words = [{'w': w['word'], 'start': w.get('start'), 'end': w.get('end'), 'score': w.get('score')}
         for w in res['word_segments']]
json.dump(words, open('build/words.json', 'w'), ensure_ascii=False, indent=1)
for w in words:
    print(f"{w['start']}–{w['end']}  {w['w']}  ({w['score']})")
