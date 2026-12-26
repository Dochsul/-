# AINA Studio

Конвейер медицинских 3D-роликов. Порядок работы: `.claude/skills/aina-medical-3d-video/SKILL.md`. Бесплатные GPU и модели: `GPU.md`. Источники 3D и лицензии: `ASSETS.md`.

```bash
bash aina-studio/setup.sh
cd aina-studio/projects/compare-test
/opt/aina-tts/bin/python ../../scripts/tts_qwen.py
NLTK_DATA=/opt/aina-models/nltk_data /opt/aina-align/bin/python ../../scripts/align.py
/opt/aina-venv/bin/python scene.py --out build/frames --samples 6
bash ../../scripts/assemble.sh .
```

`projects/gallbladder-test` — первый черновик с процедурными органами, сохранён для сравнения.

## Состояние инструментов (25.12.2026)

| Инструмент | Состояние | Лицензия / стоимость |
|---|---|---|
| Blender 5.3.1 (`bpy`) | работает, CPU; Cycles выбран вместо EEVEE | GPL |
| Z-Anatomy | модели органов и протоков подключены | CC BY-SA 4.0, нужна атрибуция |
| BodyParts3D (отдельно) | не скачивался: сайт закрыт сетевой политикой | CC BY 4.0 |
| Qwen3-TTS VoiceDesign | работает, русский синтетический голос | Apache 2.0 |
| WhisperX 3.8.6 | работает, выравнивание слов | BSD-2 |
| faster-whisper (large-v3-turbo) | проверка произношения | MIT |
| Piper irina | запасной черновой голос | лицензию голоса проверить |
| Remotion 4.0.551, FFmpeg | монтаж работает | Remotion бесплатен для команд до 3 человек |
| ComfyUI, Wan2.2, LTX | не установлены: нет GPU | см. `GPU.md` |
| Blender MCP, ElevenLabs MCP | прописаны в `.mcp.json`, не проверены | MIT; озвучка ElevenLabs платная, лимит периода исчерпан |
| Fal, Kling, Veo, Seedance | не запускались | платные |
