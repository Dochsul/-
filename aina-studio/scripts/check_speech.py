"""Обратное распознавание озвучки точной моделью: python check_speech.py файл.wav ..."""
import sys
from faster_whisper import WhisperModel
m = WhisperModel('large-v3-turbo', device='cpu', compute_type='int8', download_root='/opt/aina-models')
for f in sys.argv[1:]:
    print(f.split('/')[-1], ' '.join(s.text for s in m.transcribe(f, language='ru', beam_size=5)[0]))
