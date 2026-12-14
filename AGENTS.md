# Вход для агентов

Перед работой прочитайте `.agents/skills/project-pipeline/SKILL.md` — единый
проектный контракт, затем назначенную роль `agents/<роль>.md` и входные файлы
handoff. Без явно назначенной роли вход — `agents/router.md`.

По операции загрузите `.agents/skills/versioning/SKILL.md`,
`.agents/skills/completion/SKILL.md` или `.agents/skills/smoke/SKILL.md`.
Существующие `openspec-*` skills используйте из того же общего каталога;
не копируйте и не переписывайте generated skills.

Discovery, ограничения CLI и источники: `docs/instructions/agents.md`.
Переход planning → backend автономный; PASS не разрешает завершение/релиз.
