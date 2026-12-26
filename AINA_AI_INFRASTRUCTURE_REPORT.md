# AINA AI Infrastructure Report

Дата: 2026-12-25 (UTC). Окружение: облачная сессия Claude Code, репозиторий `Dochsul/-`, окружение «Global Aina Nutrition site».

Резервная копия конфигураций до изменений: `/root/backup-aina-ai-1798233456` (`.claude.json`, `settings.json`). Рабочие проекты и файлы не удалялись.

## 1. Аудит окружения

| Компонент | Версия / статус |
|---|---|
| Claude Code | 2.1.358 |
| Node.js / npm / npx | v22.24.0 / 10.9.9 / 10.9.9 |
| Git | 2.43.0 |
| Python | 3.13.18 |
| GitHub CLI | 2.89.0 |
| gwscli (официальный Google Workspace CLI) | 1.0.24 |

Найдено и исправлено:
- Ошибочно установленный community-пакет `@googleworkspace/cli` (команда `gws` 0.22.5) конфликтовал с официальным `gwscli`. Удалён.
- В `~/.claude.json` оставалась неработающая MCP-запись `stitch` (OAuth вместо API-ключа). Удалена, пока нет ключа.
- Не тронуты: 150+ плагинов `synced` из claude.ai, уже работавшие до начала сессии. Конфликт `rootly` (дубликат синхронизированного плагина) существовал до моих изменений и не исправлялся.

## 2. Установленные инструменты

| # | Инструмент | Официальный источник | Лицензия | Версия | Установлено |
|---|---|---|---|---|---|
| 1 | Elephant-Goldfish Model (EGM), плагин `egm@egm` | github.com/google/elephant-goldfish-model | Apache-2.0 | 0.2.0 | 13 агентов-ревьюеров, команда `/egm`, 10 SKILL.md |
| 2 | Agent Skills, плагин `agent-skills@addy-agent-skills` | github.com/addyosmani/agent-skills | MIT | 0.6.21 | 26 SKILL.md, команды `/spec /plan /build /test /review /ship`, 5 агентов |
| 3 | Stitch Skills (глобально) | github.com/google-labs-code/stitch-skills | Apache-2.0 | — | 16 навыков в `~/.claude/skills` |
| 4 | Google Workspace CLI `gwscli` + skill | github.com/googleworkspace/cli (npm `@googleworkspace/gwscli`) | Apache-2.0 | 1.0.24 | `gwscli` CLI, skill `gwscli/SKILL.md` |

## 3. Выбор Agent Skills

Проект из ролика с «более 120 000 звёзд» — `addyosmani/agent-skills`: 126 750 звёзд, MIT, обновлён 2026-12-23. Его lifecycle (`/spec → /plan → /build → /test → /review → /ship`) совпадает с описанием «навыки на каждом этапе разработки».

| Репозиторий | Звёзды | Лицензия | Решение |
|---|---|---|---|
| addyosmani/agent-skills | 126 750 | MIT | Установлен |
| anthropics/skills | 212 217 | не найден файл LICENSE в корне (лицензия по навыкам) | Не установлен: навыки документов (docx/pdf/pptx/xlsx) уже доступны через встроенные `anthropic-skills:*`, полный каталог не ставился без анализа |
| VoltAgent/awesome-agent-skills | не проверено (запрос к API не вернул данные) | MIT | Не установлен: это каталог-список, а не набор навыков |

Не устанавливались непроверенные сторонние скрипты и каталоги целиком.

## 4. Статусы MCP-серверов

| Сервер | Статус | Что нужно |
|---|---|---|
| Stitch MCP (`https://stitch.googleapis.com/mcp`) | **Не подключён.** Эндпоинт доступен (без ключа отвечает 400). Сервер требует ключ в заголовке `X-Goog-Api-Key`; OAuth-подключение отвергнуто. | Ключ Stitch API от владельца |
| gwscli (MCP) | Не применимо: у `gwscli` нет `mcp`-подкоманды. Работа через CLI и skill. | — |
| Остальные MCP из списка сессии | Не относятся к задаче; сбои ERR_PROXY_TUNNEL / отсутствующие переменные не исправлялись | — |

## 5. Google Workspace: авторизация

Статус: `No logged in user found`. Установлен только CLI. Чтения почты/Диска/Календаря пока нет.

Сервисы в справке `gwscli` 1.0.24: `gmail`, `drive`, `docs`, `sheets`, `calendar`, `slides`, `tasks`, `people`, `chat`. Google Forms в этой версии `gwscli` нет (в справке не значится), поэтому интеграция с Forms не настроена. Нужна будущая версия CLI или отдельный API-доступ.

Начальный доступ только на чтение:
```
gwscli auth setup                       # OAuth-клиент GCP (нужен gcloud)
gwscli auth login drive list_recent_files
gwscli auth login gmail --bundle=readonly
gwscli auth login calendar --bundle=readonly
```
Вход открывает браузер, поэтому его нужно выполнить на вашей машине или в сессии с браузером.

## 6. Сетевые изменения

- Добавлен хост `dl.google.com` в разрешённые хосты окружения «Global Aina Nutrition site» (одобрено вами). Нужен, чтобы официальный `gwscli` скачал свой бинарник.
- Других сетевых изменений нет. Ключи не сохранялись.

## 7. Результаты тестов

| Тест | Результат |
|---|---|
| `claude plugin list` показывает `egm@egm` и `agent-skills@addy-agent-skills` включёнными | Пройден |
| `claude plugin validate` для EGM | Пройден с предупреждениями (проверка безопасности и политик) |
| `claude plugin validate` для Addy | Пройден с предупреждениями |
| Навыки EGM и Addy загружены в текущую сессию (видны в списке агентов и skills) | Пройден |
| Stitch-навыки в `~/.claude/skills` (16 шт.) видны в сессии | Пройден |
| Доступность эндпоинта Stitch (HTTP 400 без ключа) | Пройден: сервер отвечает |
| `gwscli version` | Пройден: 1.0.24 |
| Вызов Stitch MCP, генерация экрана | **Не выполнен**: нет ключа |
| `gwscli` чтение Gmail/Drive/Calendar | **Не выполнен**: нет входа |
| `/egm` полный прогон на реальной спецификации | **Не выполнен**: интерактивная команда, требует вашей задачи |
| Перезапуск Claude Code и сохранность после перезапуска | **Не выполнен**: перезапуск из этой сессии невозможен. Плагины записаны в пользовательскую конфигурацию (`~/.claude.json`, `~/.claude/plugins`), сохранятся при сохранении окружения |

## 8. Бесплатные лимиты и расходы

- EGM, Addy agent-skills, Stitch Skills, gwscli: открытый код, без платы за установку.
- EGM запускает несколько параллельных агентов-ревьюеров. Это расходует квоту модели, особенно на больших спецификациях.
- Stitch: бесплатный тариф и лимиты генераций не проверялись. Перед массовой генерацией проверьте условия на stitch.withgoogle.com.
- Google Workspace API: бесплатно в рамках квот Google; квоты не проверялись.
- Платные подписки и API-кредиты не подключались.

## 9. Обнаруженные и исправленные ошибки

1. Конфликт пакетов `gws` (community) и `gwscli` (официальный): community удалён.
2. Неработающая MCP-запись Stitch (OAuth вместо API-ключа): удалена.
3. Официальный `gwscli` блокировался сетью (`dl.google.com`): хост добавлен с вашего одобрения.
4. Отсутствовал `CLAUDE.md` в репозитории: создан.

## 10. Оставшиеся ограничения

- Stitch MCP не подключён (нужен ключ).
- Google Workspace не авторизован (нужен вход).
- Нет полного функционального теста: Stitch-генерация, Gmail/Drive чтение, `/egm`-прогон.
- Не проверен перезапуск Claude Code.
- Список навыков Stitch и `gwscli` не сверялся с актуальными версиями на момент каждой сессии.

## 11. Действия, требующие вашего участия

1. **Stitch API-ключ.** Создайте ключ на stitch.withgoogle.com → Settings → API Keys. Затем выполните в своём терминале:
   `claude mcp add --transport http stitch https://stitch.googleapis.com/mcp --header "X-Goog-Api-Key: ВАШ_КЛЮЧ" --scope user`
   Ключ не передавайте в чат. Для сессий в облаке ключ лучше добавить в Network secrets окружения на claude.ai.
2. **Google-вход.** Выполните `gwscli auth setup` и `gwscli auth login ...` на своей машине, как в разделе 5.
3. **Решение по `anthropics/skills`.** Если нужен полный каталог, скажите, какие навыки устанавливать.
4. **Подтверждение по коммиту.** Файлы `CLAUDE.md` и этот отчёт созданы в ветке `claude/determined-ride-4v25pi`.


## 12. Обновление: сессия после восстановления

- **XMemo** (`xmemo@synced`, эндпоинт `https://xmemo.dev/mcp`): хост разрешён в окружении (с одобрением). Эндпоинт отвечает HTTP 401, плагин ждёт OAuth-вход через `/mcp` в Claude Code. Пока не авторизован: инструменты XMemo недоступны, checkpoint не сохранён. Тест не пройден.
- **Google-коннекторы claude.ai** (Gmail, Google Calendar, Google Drive): подключены. Проверено на чтение: календари (2), список писем за 7 дней по метаданным (содержимое не читалось), поиск файлов Диска без содержимого. Тест пройден. Отдельная CLI-авторизация для этих сервисов не нужна.
- **Предупреждения безопасности (`claude plugin validate`)**:
  - EGM: «No marketplace description provided» (косметическое). Проверка безопасности и политик не выполняется этой командой; сообщено «Validation passed with warnings».
  - Agent Skills: «CLAUDE.md at the plugin root is not loaded as project context» (информационное, не влияет на навыки).
  - Semgrep Guardian: хук при записи файла сообщил «Not logged into Semgrep Guardian». Вход требует OAuth; сканирование не выполнено.
- **Воспроизводимость**: добавлен `scripts/setup-ai-infra.sh` (идемпотентный, без секретов, с резервной копией `~/.claude.json`). Синтаксис проверен (`bash -n`); полного прогона на чистой сессии не делалось.
- **CLAUDE.md**: добавлен раздел «Восстановление контекста и продолжение работы».
- **Бесплатные лимиты**: не проверены по официальным страницам этой сессией. Открытые лицензии (MIT, Apache-2.0) бесплатны; лимиты Stitch, XMemo и Google API нужно сверить с их условиями.

### Ручные шаги пользователя (сводка)
1. XMemo: в Claude Code выполнить `/mcp` → xmemo → Authenticate.
2. Stitch: claude.ai → настройки окружения «Global Aina Nutrition site» → Network secrets → хост `stitch.googleapis.com`, заголовок `X-Goog-Api-Key`, ключ (в мобильном браузере).
3. Semgrep: войти через `/mcp` или инструмент Semgrep Guardian, если нужен SAST-скан.
