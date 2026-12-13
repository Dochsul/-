# AUTONOMOUS KIDS ANIMATION STUDIO

Универсальная студия детских сериалов внутри AINA AI STUDIO. В коде нет ни одного персонажа или
бренда. Каждый сериал — это папка с JSON в `projects/`, и студия создаёт таких сериалов сколько угодно.

## Конвейер

| Этап | Что делает | Где |
|---|---|---|
| Исследование | закономерности успешных каналов, наука, правила YouTube | `../docs/04-kids-research.md` |
| Концепции | несколько оригинальных идей → оценки → проверка названий на сходство с франшизами | `prompts/01`, `aina-kids rank` |
| Библия | персонажи (внешность, пропорции, одежда, цвета, голос, seed), мир, стиль | `prompts/02`, `bible.py` |
| Сценарий | эпизод под возраст: длина фраз, темп, повторы, учебная цель | `prompts/03`, `age.py`, `formats.py` |
| Проверка сценария | опасные темы, скрытая реклама, темп, длительность, повторы (ru/en/fr) | `aina-kids check` |
| Голоса | оригинальный синтетический голос на персонажа (Qwen3 VoiceDesign), затем клон → одинаковый голос в каждой серии | `voices.py` + Voice Studio |
| Аниматик / сборка | карточки сцен (или кадры из Image/Video Studio), диалог, SRT, громкость −16 LUFS, MP4 | `animatic.py` |
| Проверка видео | вспышки (> 3 в секунду), громкость, true peak, частота склеек | `aina-kids check-video` |
| Метаданные | название, описание, главы, теги, made_for_kids, пометка об ИИ | `metadata.py` |
| Ожидают модулей | генерация кадров и видео (GPU), липсинк, мелодии песен | Video, Avatar, Music Studio |

## Команды

```bash
pip install -e ../voice_studio -e .
aina-kids bands | formats
aina-kids rank projects/concepts/*.json
aina-kids check projects/nimbo-and-kip/series.json projects/nimbo-and-kip/episodes/ep001_en.json
aina-kids produce projects/nimbo-and-kip/series.json projects/nimbo-and-kip/episodes/ep001_en.json
aina-kids check-video out.mp4 --age 3-5
pytest
```

`produce` без нейросетевого TTS собирает черновой аниматик с роботизированными голосами eSpeak и
помечает его как `draft_voices`. С флагом `--no-draft` команда в такой ситуации отказывается работать.

## Пилот: «Nimbo & Kip» (3–5 лет)

Победитель сравнения трёх концепций (`projects/concepts/`). Облачко, чей цвет показывает чувства, и
ёжик — мастер воздушных змеев. Эпизод 1 «The Kite in the Tree» / «Змей на дереве» учит называть
чувства «грустно/радостно» и успокаиваться дыханием на счёт «раз-два-три». Перед публикацией
названия нужно проверить по базам товарных знаков.
