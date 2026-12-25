# AINA Studio

Конвейер медицинских 3D-роликов. Порядок работы: `.claude/skills/aina-medical-3d-video/SKILL.md`.

```bash
bash aina-studio/setup.sh
cd aina-studio/projects/gallbladder-test
/opt/aina-venv/bin/python ../../scripts/tts.py
/opt/aina-venv/bin/python scene.py --out build/frames --samples 10 --width 540
bash ../../scripts/assemble.sh .
```

## Состояние инструментов (проверено 25.12.2026)

| Инструмент | Состояние | Лицензия / стоимость |
|---|---|---|
| Blender 5.3.1 (`bpy` из PyPI) | работает, только CPU | GPL, бесплатно |
| FFmpeg 6.1 | работает | бесплатно |
| Remotion 4.0.551 | см. результат теста | бесплатно для частных лиц и компаний до 3 человек |
| Remotion Agent Skills | ставится из GitHub | файла лицензии в репозитории нет |
| faster-whisper 1.2.1 (small) | работает | MIT |
| Piper, голос ru_RU-irina-medium | работает, только для черновиков | лицензию голоса проверить до публикации |
| Blender MCP (blender-mcp 2.0.0) | прописан в `.mcp.json`, **не проверен**; нужен настольный Blender | MIT |
| ElevenLabs MCP (elevenlabs-mcp 0.12.2) | прописан, **не проверен**; нужен API-ключ. Коннектор ElevenLabs отвечает, но лимит периода исчерпан | MIT, озвучка платная |
| Fal AI SDK | не установлен; нужен ключ и согласие на расходы | платно |
| Kling / Veo / Seedance | доступны через Higgsfield (0 кредитов) и другие платные сервисы, не запускались | платно |
| ComfyUI и открытые видеомодели | не установлены: нет GPU | — |
| Анатомические библиотеки | не подключены: BodyParts3D (CC BY-SA 2.1 JP), сайты закрыты сетевой политикой | CC BY-SA |
