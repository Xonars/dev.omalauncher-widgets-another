# Инструкции разработчикам и ИИ-агентам

## Общий контекст OMA

Перед изменениями прочитайте [OMA Development Context](https://github.com/Xonars/dev.oma-ecosystem/tree/main/docs/platform) (до его merge — [PR #60](https://github.com/Xonars/dev.oma-ecosystem/pull/60)). Общие architecture, ownership, decisions, roadmap и dated project state ведутся там; не копируйте их в локальный roadmap. Сверяйте актуальные main и открытые PR всех затронутых репозиториев, действующие реализации, активный Toolchain и exact build results. Если доступа к устройству нет, укажите ограничение. Локальные правила этого репозитория остаются в силе. Не дублируйте общий build/release/publish CLI вне dev.oma-toolchain. Не меняйте ключи, данные, trust checks и приоритет без согласования. Fast для промежуточных итераций, целевые тесты по риску, итоговый Verified изменённых APK перед merge; документационные изменения не требуют нового APK. Merge и публикация — только после согласия владельца. После этапа обновите общий PROJECT_STATE, при необходимости DECISIONS и ROADMAP.

## Границы OWL

Читайте [README](README.md), [OWL language](docs/LANGUAGE.md), [Spatial HIG](docs/design/HIG.md), [AI guidelines](docs/design/AI_GUIDELINES.md), [local publication](docs/LOCAL_OWL_PUBLISH.md). Сохраняйте авторство, ресурсы, совместимость compiler level и пользовательские данные. Не заменяйте отредактированные seeded files. Key/DevKit сохраняет pinned per-app identity, typed requests, explicit consent; не расширяйте signer в generic execution service. Не переносите общие managed publishers обратно из Toolchain; исторические source copies и OWL-specific inputs остаются до проверенной миграции. Не публикуйте gh-pages автоматически при merge. Проверяйте compiler, catalog, resource digests, previews и affected tests.
