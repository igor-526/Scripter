# Агентный процесс и обнаружение инструкций

Единый источник правил — `.agents/skills/`. Проектные skills:
`project-pipeline`, `versioning`, `completion`, `smoke`. Их `SKILL.md` содержит
YAML `name` / `description` и русскую инструкцию. Role-файлы `agents/*.md`
и CLI адаптеры только выбирают роль/ссылаются на источник, не копируют правила.
OpenSpec-generated `openspec-*` здесь же: используйте их как есть; не создавайте
вторую копию и не переписывайте при настройке другого CLI.

Общий вход — [AGENTS.md](../../AGENTS.md). Он направляет к
[пайплайну](../../.agents/skills/project-pipeline/SKILL.md) и назначенной роли.
Без назначенной роли начните с router. Router только делегирует через нативный
механизм субагентов/задач конкретного инструмента; Markdown не исполняет DAG.
Необходимые переходы/возвраты и приёмка хранятся в skill, не в адаптерах.
Переход planner → backend автоматический без искусственной паузы; gate
возвращает замечания через router до PASS. Только явная просьба или реальный
вопрос/блокер допускают остановку до PASS. PASS не разрешает выпуск/закрытие.

## Реальная загрузка по инструментам

| Поверхность | Вход / discovery в этом репозитории |
|---|---|
| Codex CLI | Корневой `AGENTS.md`; repository skills в `.agents/skills` от cwd до repo root. Отдельная `.codex/skills` копия не нужна |
| Cursor Agent (IDE / Agents Window) | Общий `.agents/skills` и тонкое `.cursor/rules/project.mdc` с `alwaysApply: true`, направляющее к `AGENTS.md` |
| Cursor Terminal UI | Корневой `AGENTS.md` — общий вход; `.mdc` этой поверхностью не читается. Таблица Skills не объявляет repository `.agents/skills` местом автоматического discovery Terminal UI: загрузить нужные общие `SKILL.md` по инструкции из `AGENTS.md`/явного prompt, без копирования |
| Claude Code | `.claude/CLAUDE.md` импортирует `../AGENTS.md`; четыре `.claude/skills/*/SKILL.md` — обнаруживаемые тонкие адаптеры, требующие прочитать соответствующий общий skill |
| Другой CLI | Поддержка `AGENTS.md` и skills не предполагается. Передать явным prompt: «Прочитай AGENTS.md и .agents/skills/project-pipeline/SKILL.md; роль …; задача …; change …; scope …». Если нужен постоянный адаптер — только документированный loader инструмента и ссылка на общий источник |

Claude адаптер содержит только метаданные discovery и путь, не копию
канонического текста. Остальные generated OpenSpec skills Claude может
прочитать по явному пути из handoff; их автоматическая регистрация здесь
не обещается. Новому проектному skill добавляют такой же тонкий адаптер
только для инструмента, которому он действительно нужен.

## Проверка загрузки, а не предположение

После изменения адаптеров начните свежую сессию инструмента из repo root.
Попросите перечислить загруженные instruction files, доступные project skills
и назначенную роль. Для Codex проверьте `/skills`, для Claude — autocomplete
slash-команд, для Cursor — меню skills доступной поверхности.
Затем явно вызовите нужный skill и попросите назвать путь **канонического**
источника. Проверка наличия файла не доказывает загрузку клиентом.

Для Codex явный вызов — `$project-pipeline`, для Claude — `/project-pipeline`;
в любой среде разрешён явный запрос прочитать файл по пути. Проверяйте,
что исполнитель следует узкому scope handoff, а не стартует router повторно.
Инструкции не заменяют permissions/hook sandbox и не создают subprocess:
для автономного DAG клиенту нужен реальный инструмент делегирования. Если его
нет, router сообщает блокер и не симулирует независимых исполнителей.

Обычная разработка обновляет верхнее «Не выпущено» через `versioning`.
`completion` активируется только отдельной прямой командой. Финальная sync,
archive, commit, tag, выпуск, новая ветка и закрытие не следуют из PASS.

## Официальные первичные источники

Проверено 11 декабря 2026: web open/search в этой сессии не вернул текста;
ниже официальные страницы дополнительно прочитаны через HTTPS из консоли.
Не переносите discovery одной поверхности или версии на все CLI.

- [Codex: Agent Skills](https://developers.openai.com/codex/skills/) — `.agents/skills`, discovery от cwd к repo root.
- [Codex: AGENTS.md](https://developers.openai.com/codex/guides/agents-md/) — instruction hierarchy.
- [Cursor: Skills](https://cursor.com/docs/context/skills) — таблица discovery, различия Agents Window / Terminal UI.
- [Cursor: Rules](https://cursor.com/docs/context/rules) — `.cursor/rules`, MDC и `alwaysApply`.
- [Claude Code: Skills](https://code.claude.com/docs/en/skills) — `.claude/skills/<name>/SKILL.md` и slash invocation.
- [Claude Code: Memory](https://code.claude.com/docs/en/memory) — `.claude/CLAUDE.md` и `@path` imports.
