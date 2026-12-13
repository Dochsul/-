# Prompt: episode script

---
Write `projects/<id>/episodes/ep{NNN}_{lang}.json` (see `aina_kids/bible.py` Episode/Scene/Line).
Rules for age band {AGE_BAND} (from `aina_kids/age.py`): max words per sentence, max new words,
min seconds per shot, max cuts per minute, speech pace; key words repeated at least the band's
`key_word_repeats` times; one `learning_goal`; problems are small and always resolved kindly;
a song scene with a simple movement children can copy.
Write the other language versions as natural adaptations, not word-for-word translations.
Then: `aina-kids check projects/<id>/series.json projects/<id>/episodes/ep001_en.json`; fix every
error and review every warning before `aina-kids produce`.
