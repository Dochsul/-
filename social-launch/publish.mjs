// Публикация одного видео в Instagram Reels, TikTok и YouTube Shorts через Upload-Post.
// Использование:
//   node publish.mjs first_video.json            -> только проверка (dry run), ничего не публикуется
//   node publish.mjs first_video.json --publish  -> реальная публикация/планирование
// Ключ берётся из переменной окружения UPLOAD_POST_API_KEY (файл .env не коммитьте).

import { readFileSync, existsSync } from 'node:fs';
import { resolve, dirname } from 'node:path';
import { fileURLToPath } from 'node:url';
import { UploadPost } from 'upload-post';

const here = dirname(fileURLToPath(import.meta.url));

// Простая загрузка .env без внешних зависимостей
const envPath = resolve(here, '.env');
if (existsSync(envPath)) {
  for (const line of readFileSync(envPath, 'utf8').split('\n')) {
    const m = line.match(/^\s*([A-Z_]+)\s*=\s*(.*?)\s*$/);
    if (m && !process.env[m[1]]) process.env[m[1]] = m[2].replace(/^["']|["']$/g, '');
  }
}

const configFile = process.argv[2] || 'first_video.json';
const doPublish = process.argv.includes('--publish');
const cfg = JSON.parse(readFileSync(resolve(here, configFile), 'utf8'));

const videoPath = resolve(here, cfg.video);
if (!existsSync(videoPath)) {
  console.error(`Видео не найдено: ${videoPath}`);
  process.exit(1);
}
// Защита: любое значение, начинающееся с "<", — незаполненный placeholder из шаблона.
const leftovers = [];
(function scan(node, path) {
  if (typeof node === 'string' && node.trimStart().startsWith('<')) leftovers.push(path);
  else if (Array.isArray(node)) node.forEach((v, i) => scan(v, `${path}[${i}]`));
  else if (node && typeof node === 'object')
    for (const [k, v] of Object.entries(node)) if (!k.startsWith('_')) scan(v, path ? `${path}.${k}` : k);
})(cfg, '');
if (leftovers.length) {
  console.error('В конфиге остались незаполненные поля:\n  ' + leftovers.join('\n  '));
  process.exit(1);
}

// Собираем платформенные параметры. Имена полей взяты из README SDK upload-post.
function buildPayload(name, p) {
  const base = {
    user: cfg.profile,
    platforms: [name],
    title: [p.title, p.hashtags].filter(Boolean).join('\n'),
  };
  if (cfg.schedule?.scheduledDate) {
    base.scheduledDate = cfg.schedule.scheduledDate;
    base.timezone = cfg.schedule.timezone;
  }
  if (p.firstComment) base.firstComment = p.firstComment;
  if (name === 'instagram') base.instagramMediaType = p.instagramMediaType || 'REELS';
  if (name === 'tiktok') base.tiktokPrivacyLevel = p.tiktokPrivacyLevel || 'PUBLIC_TO_EVERYONE';
  if (name === 'youtube') {
    base.title = p.title;
    base.description = p.description;
    base.youtubeTags = p.youtubeTags;
    base.youtubePrivacyStatus = p.youtubePrivacyStatus || 'public';
  }
  return base;
}

const jobs = Object.entries(cfg.platforms).filter(([, p]) => p.enabled);

if (!doPublish) {
  console.log('DRY RUN — ничего не отправлено. Проверьте payload:\n');
  for (const [name, p] of jobs) {
    console.log(`--- ${name} ---`);
    console.log(JSON.stringify(buildPayload(name, p), null, 2));
  }
  console.log('\nЧтобы опубликовать: node publish.mjs ' + configFile + ' --publish');
  process.exit(0);
}

const key = process.env.UPLOAD_POST_API_KEY;
if (!key) {
  console.error('Нет UPLOAD_POST_API_KEY. Добавьте его в .env (см. README.md, шаг 3).');
  process.exit(1);
}

const client = new UploadPost(key);
for (const [name, p] of jobs) {
  try {
    const res = await client.upload(videoPath, buildPayload(name, p));
    console.log(`[${name}] отправлено:`, JSON.stringify(res));
  } catch (err) {
    console.error(`[${name}] ошибка:`, err?.message || err);
  }
}
