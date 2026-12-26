"""Свойства композиции «words»: overlay.json + метки WhisperX → build/props.json. Аргумент: папка проекта."""
import glob
import json
import sys

p = sys.argv[1]
D = json.load(open(p + '/build/timing.json'))['duration']
W = json.load(open(p + '/build/words.json'))
O = json.load(open(p + '/overlay.json'))


def word(s):
    return next(w for w in W if w['w'].lower().strip('.,«»') == s.lower())


cues = [{'word': c['word'], 'start': word(c['at'])['start'], 'end': word(c['at'])['end'] + c.get('hold', .5)} for c in O['cues']]
for a, b in zip(cues, cues[1:]):
    a['end'] = min(a['end'], b['start'])
cards = [{**c, 'start': word(c['at'])['start'], 'end': word(c['until'])['start'] if 'until' in c else D + 1} for c in O['cards']]
n = len(glob.glob(p + '/build/frames/?????.png'))
assert n >= round(D * 30), f'кадров {n} из {round(D * 30)}: рендер не закончен'
json.dump({'duration': D, 'frameCount': n, 'watermark': O['watermark'], 'note': O['note'], 'cues': cues, 'cards': cards},
          open(p + '/build/props.json', 'w'), ensure_ascii=False)
