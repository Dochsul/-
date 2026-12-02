# Публикация Reels / TikTok / Shorts из Claude Code

## Шаг 1. Создайте бесплатный аккаунт Upload-Post
Зайдите на https://www.upload-post.com, зарегистрируйтесь и создайте профиль (его имя — поле `profile` в конфиге).
В разделе подключения аккаунтов привяжите Instagram, TikTok и YouTube.

## Шаг 2. Получите API-ключ
В личном кабинете Upload-Post откройте раздел API Keys и создайте ключ. Он начинается с произвольной строки, скопируйте его целиком.

## Шаг 3. Вставьте ключ в файл `.env`
В папке `social-launch/` создайте файл `.env` (он уже в `.gitignore`):

```
UPLOAD_POST_API_KEY=вставьте_сюда_ключ
```

Ключ нигде больше не нужно указывать. Не вставляйте его в чат и не коммитьте `.env`.

## Шаг 4. Заполните шаблон и запустите
1. Положите видео в `social-launch/videos/first_video.mp4`.
2. Откройте `first_video.json` и замените все значения в `<...>`.
3. Проверка без публикации:
   ```bash
   cd social-launch && npm install && node publish.mjs first_video.json
   ```
4. Публикация или отложенный постинг (для отложки задайте `schedule.scheduledDate`, например `"2027-01-15T18:00:00"`):
   ```bash
   node publish.mjs first_video.json --publish
   ```

## Важно про тариф
- По данным поисковой выдачи, бесплатный план Upload-Post даёт около 10 загрузок в месяц и 2 профиля. Я не смог открыть официальную страницу тарифов из этой среды, поэтому проверьте лимиты и покрытие платформ (особенно TikTok на бесплатном плане) в кабинете.
- Скрипт отправляет по одному вызову на каждую платформу, так что одно видео в трёх платформах расходует три загрузки из лимита.

## Что делают скиллы (установлены глобально)
Упаковка: `hook-writer`, `short-form-video-script`, `reels-script`, `tiktok-script`, `youtube-shorts`, `caption-writer`, `hashtag-strategy`, `instagram-seo`, `social-seo`, `youtube-publishing-and-metadata`, `thumbnail-design`, `platform-specs-and-validation`, `brand-profile`, `voice-builder`, `content-pillars`.
Публикация: `instagram-reels-publishing`, `tiktok-video-publishing`, `scheduling-and-queue`.
Скиллы публикации из пакета ориентированы на сервис WoopSocial, а не на Upload-Post. Для публикации через Upload-Post используйте `publish.mjs`, а скиллы — для текстов, хуков и обложек.
