---
name: dios-stories
description: Channel skill of roblox-stories-bot (Dio's Stories, "the jobless CEO" comedy Shorts). Holds what the channel makes per language - the English niche and the Hindi (Indian-life) niche - and points to the format, language rules and the engine. Use when pitching, writing or changing what the channel's videos are about.
---

# Dio's Stories — channel skill

One deadpan box-headed "CEO" who talks like a hustle-culture founder and slowly shows he is the CEO of nothing.
20-30 s skits, English and Hindi (Hinglish), free models only.

| What | Where |
|---|---|
| English niche (situations the jokes come from) | `channels/english/NICHE.md` |
| Hindi niche (Indian-life theme, same CEO character) | `channels/hindi/NICHE.md` |
| The skit format (hook, build, twist, tag) | `prompts/format.md` |
| Language rules (Devanagari voice, Roman Hinglish screen) | `prompts/lang_en.md`, `prompts/lang_hi.md` |
| Which language each upload slot gets | `config.yaml` `schedule.language_at` (by audience activity) |
| The world, cast, camera | `engine/remotion/src/niches/ceo/` |

## Rules
1. The repo config holds no niche: `languages.<lang>.niche` points at the NICHE.md here; edit topics here.
2. Each NICHE.md has one `<!-- packet:niche -->` block: a bullet list, one situation per line, read by
   `pipeline/languages.py` into the idea prompt. At least 3 lines.
3. Hindi situations are Indian everyday life, written in plain English words (the idea prompt is English). No acronyms
   in capitals: the Hindi voice must say every word in Devanagari, and only CEO/AI/KPI/Q3 are auto-fixed.
4. Same character, same deadpan voice in both languages; only the world of the jokes changes.
