# CLAUDE.md — AINA Evidence (Global Aina Nutrition)

Инструкции для Claude Code в этом репозитории. Проект: статический сайт AINA Evidence,
дальнейшая разработка — личные кабинеты, магазин гайдов, конструктор меню, КБЖУ-калькулятор,
дневник, графики роста ВОЗ, CRM, AI-студия, мультиязычность RU/FR/EN.

## Фирменный стиль
- Концепция: Premium Editorial + Clinical Luxury + Modern Motherhood.
- Палитра: `#FAF4EE` (фон), `#E6D9E7` (лиловая вуаль), `#254C40` (глубокий зелёный),
  `#392439` (тёмный сливовый), `#B79559` (золото/акцент).

## Конфиденциальность и медицинские данные
- Данные о детях, здоровье, весе и рационе — особые категории персональных данных (GDPR).
  Не логируйте их, не отправляйте во внешние сервисы, не используйте реальные данные в тестах.
- Не выводите секреты (API-ключи, токены, OAuth-данные) в чат, файлы репозитория, логи или GitHub.
  Ключи запрашиваются через защищённую форму окружения, а не вставляются в код.

## Установленные инструменты (глобально, пользовательская область)
- Плагин **Elephant-Goldfish Model** (`egm@egm`, Apache-2.0, Google): `/egm` — элефант пишет
  спецификацию, гольдфиши-ревьюеры проверяют её без предыдущего контекста. Использовать для
  независимой проверки архитектуры и ТЗ до начала кодирования.
- Плагин **Agent Skills** (`agent-skills@addy-agent-skills`, MIT, addyosmani): команды
  `/spec`, `/plan`, `/build`, `/test`, `/review`, `/ship`; skills включаются по задаче.
- **Stitch Skills** (`~/.claude/skills/stitch-*`, `design-md`, `taste-design`, `enhance-prompt`,
  `site-md`, `react-vite-dashboard`, `remotion`, `shadcn-ui`; Apache-2.0, google-labs-code).
  Для UI/UX-дизайна, генерации экранов и React-компонентов. Нужен Stitch MCP (см. ниже).
- **Google Workspace CLI** `gwscli` (официальный, Apache-2.0, пакет `@googleworkspace/gwscli`)
  и его skills в `~/.claude/skills/gwscli`. Начинать только с чтения; запись — по явному запросу.
  Не путать с community-пакетами `gws` и `gws-cli`.

## Рабочий процесс (порядок)
1. Анализ идеи и требований — `interview-me`, `idea-refine`, `spec-driven-development`.
2. Техническая спецификация — `/spec`, `planning-and-task-breakdown`.
3. Независимая проверка архитектуры и ТЗ — EGM (`/egm`).
4. Дизайн — Stitch skills (`enhance-prompt` → `stitch-generate-design` → `design-md`).
5. Разработка — `incremental-implementation`, `frontend-ui-engineering`,
   `api-and-interface-design`.
6. Тесты — `test-driven-development`, `browser-testing-with-devtools`.
7. Безопасность — `security-and-hardening`, для персональных данных — GDPR-проверка.
8. Отладка — `debugging-and-error-recovery`.
9. Ревью — `code-review-and-quality`, `/review`.
10. Публикация — `shipping-and-launch`, `ci-cd-and-automation`.
11. Документация — `documentation-and-adrs`.
12. Сопровождение — `deprecation-and-migration`, `observability-and-instrumentation`.

## Правила для агента
- Перед сложными задачами выбирайте релевантный skill; не выполняйте большие изменения без спецификации.
- Не расходуйте платные API-кредиты и не подключайте платные подписки без явного согласия владельца.
- Не отключайте защитные механизмы окружения и сетевые ограничения.
- Коммиты и пуш — только по явной просьбе или по настройкам ветки.
- Не отмечайте инструмент как рабочий без реального теста.
