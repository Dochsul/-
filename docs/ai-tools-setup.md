# AI-инструменты для проекта: статус и настройка

Этот файл описывает 42 инструмента из схемы «Один руководитель и пять отделов» и то, что с ними сделано. Статусы проверены на момент записи. Установку можно повторить скриптом `scripts/setup-ai-tools.sh`.

Обозначения: ✅ установлено и проверено · 🔑 установлено или подключено, нужен вход или ключ · ❌ недоступно в облачной среде · ❓ источник не подтверждён.

## Что делает скрипт

1. Ставит ffmpeg (apt) и официальные CLI: `vercel`, `@openai/codex`, `@google/gemini-cli`, `hyperframes` (npm), `graphifyy` (PyPI через uv).
2. Ставит официальные навыки в `.claude/skills` этого проекта.

Скрипт не входит в аккаунты, не использует ключи, не публикует, не отправляет письма и посты и не подключает платные услуги.

**Важно:** навыки запускаются с полными правами агента. Перед использованием откройте `SKILL.md` и папку `scripts/` каждого навыка.

## Разработка и тесты

| № | Инструмент | Статус | Что сделать вам | Официальный источник |
|---|---|---|---|---|
| 01 | Superpowers (планировщик) | ✅ навыки загружены | — | — |
| 02 | gstack (руководитель разработки) | ❌ не установлен; нужен Bun | установить по инструкции репозитория | github.com/garrytan/gstack |
| 03 | graphify (граф кода) | 🔑 CLI установлен; интеграция не включена | решить, включать ли интеграцию (меняет CLAUDE.md и настройки) | github.com/Graphify-Labs/graphify |
| 04 | GitHub CLI | 🔑 установлен; токен не работает | `gh auth login` на вашем компьютере | cli.github.com |
| 05 | Vercel | 🔑 CLI установлен; MCP авторизован (dochsultana15) | `vercel login` перед публикацией | github.com/vercel/vercel |
| 06 | Playwright | ✅ работает | — | playwright.dev |
| 07 | Codex (OpenAI) | 🔑 CLI установлен | войти аккаунтом OpenAI | github.com/openai/codex |
| 08 | Claude HUD | ❌ не установлен | в Claude Code: `/plugin marketplace add jarrodwatts/claude-hud`, затем `/plugin install claude-hud`, затем `/claude-hud:setup` | github.com/jarrodwatts/claude-hud |

## Дизайн и видео

| № | Инструмент | Статус | Что сделать вам | Официальный источник |
|---|---|---|---|---|
| 09 | Figma | 🔑 MCP авторизован (globalainanutrition), место «View» | для правок нужно место с правом редактирования | figma.com |
| 10 | ui-ux-pro-max | ❓ источник подтверждён; установка через скрипт | проверить навык перед использованием | github.com/nextlevelbuilder/ui-ux-pro-max-skill |
| 11 | impeccable | ❓ источник подтверждён; установка через скрипт | проверить навык перед использованием | github.com/pbakaus/impeccable |
| 12 | taste-skill | ❓ источник подтверждён; установка через скрипт | проверить навык перед использованием | github.com/Leonxlnx/taste-skill |
| 13 | emil-design-eng | ❓ источник подтверждён; установка через скрипт | проверить навык перед использованием | github.com/emilkowalski/skills |
| 14 | HyperFrames (HeyGen) | 🔑 CLI установлен; MCP подключён, его инструменты видны в списке, вызов не проверялся | войти в аккаунт HeyGen/HyperFrames, если понадобится | github.com/heygen-com/hyperframes |
| 15 | Remotion | 🔑 пакет проверен; глобальной команды нет | создать проект через `npx create-video`; проверить условия лицензии | github.com/remotion-dev/remotion |
| 16 | ffmpeg | ✅ установлен, версия 6.1.1 | — | ffmpeg.org |
| 17 | Higgsfield | 🔑 MCP подключён; тариф free, 0 кредитов | пополнить кредиты для генераций | ссылка из MCP не получена |

## Рост и анализ

| № | Инструмент | Статус | Что сделать вам | Официальный источник |
|---|---|---|---|---|
| 18 | Perplexity | ❌ не установлен | ключ из Perplexity API Portal; команда `claude mcp add --transport http perplexity https://api.perplexity.ai/mcp` с заголовком Authorization | docs.perplexity.ai |
| 19 | Claude in Chrome | ❌ нужно расширение в вашем Chrome | установить расширение на своём компьютере | — |
| 20 | Firecrawl | 🔑 пакет `firecrawl-mcp` 3.46.0 проверен; ключа нет | получить `FIRECRAWL_API_KEY` на firecrawl.dev | github.com/firecrawl/firecrawl-mcp-server |
| 21 | Apify | 🔑 пакет `@apify/actors-mcp-server` 0.25.1 проверен; токена нет | создать токен в Apify | github.com/apify/apify-mcp-server |
| 22 | last30days | ❓ источник подтверждён; установка через скрипт | для части функций могут понадобиться ключи OpenAI и xAI | github.com/mvanhorn/last30days-skill |
| 23 | Gemini | 🔑 CLI установлен | войти аккаунтом Google | github.com/google-gemini/gemini-cli |
| 24 | humanizer | ❓ источник подтверждён; установка через скрипт | — | github.com/blader/humanizer |
| 25 | Metricool | 🔑 MCP подключён: бренд `aina_evidence`, Instagram и LinkedIn | — | metricool.com |

## Контент

| № | Инструмент | Статус | Что сделать вам | Официальный источник |
|---|---|---|---|---|
| 26 | GPT Image | ❌ не установлен | API-ключ OpenAI | platform.openai.com |
| 27 | Nano Banana | ❌ не установлен | платный API-ключ Google AI Studio | ai.google.dev |
| 28 | ElevenLabs | ✅ MCP подключён; тариф Creator | — | elevenlabs.io |
| 29 | Puppeteer | ❓ пакет проверен (26.3.0), не установлен; Playwright делает то же | при необходимости `npm i puppeteer` в проекте | github.com/puppeteer/puppeteer |
| 30 | Google Drive | ✅ MCP подключён | — | drive.google.com |
| 31 | Granola | ❌ официальный коннектор есть, приложение только для Mac | установить Mac-приложение; добавить коннектор в настройках claude.ai | granola.ai/integrations/claude |
| 32 | Whisper | ❌ не установлен; модели скачиваются из сети, которая может быть закрыта | при необходимости установить на своём компьютере | github.com/openai/whisper |
| 33 | Python | ✅ Python 3.13, uv 0.11.32 | — | python.org |

## Офис

| № | Инструмент | Статус | Что сделать вам | Официальный источник |
|---|---|---|---|---|
| 34 | Notion | ❓ навыки есть; подключение не проверено | подключить Notion в настройках claude.ai | notion.so |
| 35 | Gmail | ✅ MCP подключён (globalainanutrition) | отправку и черновики подтверждаете вы | mail.google.com |
| 36 | Google Calendar | ✅ MCP подключён | — | calendar.google.com |
| 37 | Slack | ❓ навыки есть; подключение не проверено | подключить Slack | slack.com |
| 38 | Zapier | ❓ навыки есть; подключение не проверено | подключить аккаунт Zapier | zapier.com |
| 39 | caveman | ❓ источник подтверждён; установка через скрипт | сэкономленные токены не проверялись: оцените по своим сессиям | github.com/JuliusBrussee/caveman |
| 40 | find-skills | ❓ источник подтверждён; установка через скрипт | — | github.com/vercel-labs/skills |
| 41 | Node.js | ✅ Node 22.23.5, npm 10.9.9 | — | nodejs.org |
| 42 | Ollama | ❌ не установлен; ollama.com не в списке разрешённых хостов | установить на своём компьютере: `curl -fsSL https://ollama.com/install.sh \| sh` | ollama.com |

## Что сохраняется между сессиями

- Подключения MCP (Figma, Vercel, GitHub, Gmail, Calendar, Drive, Higgsfield, ElevenLabs, Metricool) и созданные вами ключи: привязаны к аккаунтам.
- Установленные пакеты и CLI: не сохраняются, если контейнер пересоздан. Их восстанавливает `scripts/setup-ai-tools.sh`.
- Навыки в `.claude/skills`: при установке скриптом появятся в локальной папке проекта и не коммитятся. Если нужно хранить их в репозитории, решите отдельно.

## Что нужно сделать вам

1. GitHub CLI: `gh auth login` на своём компьютере или новый токен через настройки окружения. Токен в чат не присылайте.
2. Vercel: `vercel login` перед публикацией.
3. Codex и Gemini: войти своими аккаунтами.
4. Firecrawl и Apify: создать ключ или токен и добавить через настройки окружения.
5. Perplexity, GPT Image, Nano Banana: получить API-ключи на сайтах провайдеров и добавить через настройки окружения.
6. Claude HUD: установить командами из таблицы в своём Claude Code.
7. Notion, Slack, Zapier, Granola: подключить в настройках claude.ai.
8. Ollama, Granola (приложение), Claude in Chrome: установить на своём компьютере.
