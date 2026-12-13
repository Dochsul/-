# AINA AI STUDIO

Личная платформа генеративного ИИ на открытых бесплатных моделях, которая работает на вашем
оборудовании. Девять модулей: Voice, Video, Image, Avatar, Cinematic, Kids Animation, Music,
Trend Intelligence, Autonomous Director (статус — `docs/03-roadmap.md`).

Готово и протестировано:
- **AINA VOICE STUDIO** — клонирование голоса и озвучка (аналог основных функций ElevenLabs).
- **AUTONOMOUS KIDS ANIMATION STUDIO** (`kids_studio/`) — универсальная студия детских сериалов
  без привязки к бренду. Возрастные нормы 1–3 / 3–5 / 5–8, сравнение оригинальных концепций,
  библия персонажей, проверка сценария и видео на безопасность, оригинальные голоса персонажей,
  аниматик MP4 + субтитры + метаданные для YouTube. Подробнее — `kids_studio/README.md`.
- **Music Studio** (`music_studio/`, ACE-Step 1.5, MIT) — песни с настоящим вокалом (RU/EN/FR),
  детские песни, инструменталы, кино-музыка, SFX; проверка разборчивости пения через Whisper.
- **Image Studio** (`image_studio/`, FLUX.2 klein 4B, Apache-2.0) — изображения, CGI-персонажи
  в нескольких ракурсах с сохранением внешности, редактирование, раскадровки, апскейл.
- **Video Studio** (`video_studio/`, FastWan2.2-TI2V-5B, Apache-2.0) — видео по тексту и по
  изображению, продолжение сцены, склейка, 1080p/4K, 9:16.
- **Cinematic Studio** (`cinematic_studio/`) — монтаж: переходы, цветокоррекция, караоке-субтитры,
  кинетические титры, приглушение музыки под голос, обложка, QC (громкость, пики, чёрные кадры, фризы).
- **AINA Director** (`director_studio/`, `aina-director`) — один запрос → план → голос → кадры →
  нейровидео → музыка → монтаж → QC → MP4; автоматический или поэтапный ручной режим.
- **Trend Intelligence** (`trend_studio/`, `aina-trends`) — закономерности из ваших выгрузок YouTube Studio
  и публичной статистики официального YouTube Data API (ваш ключ).
- **AINA Studio hub** (`hub/`) — один приватный веб-интерфейс для iPhone ко всем студиям.

Реальные замеры скорости и ограничения без GPU — `docs/05-music-image-video-research.md`.

## Быстрый старт (Mac или Linux)

```bash
cd aina-studio/voice_studio
./scripts/install.sh chatterbox     # или qwen3 (отдельное окружение). Ставит FFmpeg, SoX, Python, модель
./scripts/run.sh                    # открыть http://127.0.0.1:7860
./scripts/run.sh --lan              # доступ с iPhone в той же Wi-Fi сети, по токену
```

На iPhone откройте адрес в Safari, затем «Поделиться» → «На экран Домой». Приложение установится
как PWA.

## Что умеет модуль 1

- Голосовой профиль из вашей записи (10–30 с; можно записать прямо в браузере). Обязательна
  отметка согласия. Профиль хранится приватно и переиспользуется без повторной обработки.
- Две открытые модели клонирования с разрешённым коммерческим использованием: **Chatterbox
  Multilingual** (MIT) и **Qwen3-TTS** (Apache-2.0). Русский, французский, английский.
- Выразительность (эмоция), скорость без изменения тона, паузы `[pause 0.8]`.
- Медицинские словари произношения (HbA1c, D3, мг/дл, ЖКТ…) и ваши собственные словари.
- Длинные тексты: автоматическое деление на фразы. Диалоги с несколькими голосами. Пакетная озвучка.
- Шумоподавление и нормализация громкости (−16 LUFS). Экспорт WAV (48 кГц, 24 бит) и MP3.
- История генераций, очередь заданий, веб-интерфейс RU/FR/EN, CLI и HTTP API для агентов.

Резервный движок eSpeak NG — роботизированный системный голос без клонирования. Он нужен только
для тестов и черновиков, и интерфейс прямо это помечает.

## Структура

```
aina-studio/
  SKILL.md, AGENTS.md          мастер-скилл и роли агентов (Claude Code / Codex / ChatGPT)
  docs/01-research-voice.md    сравнение моделей и лицензий
  docs/02-hardware.md          требования к оборудованию и как его проверить
  docs/03-roadmap.md           9 модулей, статус и критерии готовности
  docs/04-kids-research.md     исследование детских каналов, наука, правила YouTube, лицензии
  voice_studio/                Voice Studio: код, тесты, скрипты
  docs/05-music-image-video-research.md  музыка, изображения, видео, липсинк, бесплатные GPU
  voice_studio/ kids_studio/ music_studio/ image_studio/ video_studio/
  cinematic_studio/ director_studio/ trend_studio/  студии: код, тесты, скрипты
  hub/                         единый приватный веб-интерфейс (PWA) для iPhone
```

## Данные и безопасность

Все данные лежат в `~/.aina-studio` (путь меняется через `AINA_DATA_DIR`), вне репозитория. Права
доступа: 0700 на папки, 0600 на файлы. Сервер по умолчанию доступен только с этого компьютера.
Работать в сети без `AINA_TOKEN` он отказывается. Ничего не отправляется сторонним сервисам. Веса
моделей один раз скачиваются с huggingface.co. Резервная копия — это копия папки `~/.aina-studio`:

```bash
tar czf aina-backup-$(date +%F).tgz -C ~ .aina-studio
```

## Тесты

```bash
cd voice_studio && pytest            # 47 тестов
cd kids_studio && pytest             # 28 тестов (вкл. сквозной рендер аниматика и песню)
cd music_studio && pytest            # + AINA_TEST_MUSIC=1 для реальной генерации
cd image_studio && pytest; cd video_studio && pytest; cd hub && pytest
cd cinematic_studio && pytest; cd director_studio && pytest; cd trend_studio && pytest
# Проверка клонирования на машине с весами:
AINA_TEST_CLONING=1 AINA_TEST_REFERENCE=~/my_voice.wav pytest -k cloning
```
