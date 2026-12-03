# OMA · обновление

Автор оригинала: [Xonars](https://github.com/Xonars/dev.omalauncher-widgets-another).

Локальная разработка; сведения об исходных компонентах и лицензиях сохранены в файлах.

Локальная упаковка и сопровождение: Xonars. Исходная лицензия: Не указана в OWL; см. исходники и зависимости. Уведомления о лицензиях в исходниках и ресурсах сохранены.

При первом запуске скачивается пакет ресурсов с этого магазина, проверяется SHA-256 и устанавливается в собственный каталог `~/.local/share/omalauncher-store/xonars-oma-update/`. Требуется сеть; установленные ресурсы доступны офлайн. Личные файлы и исходные помощники телефона не перезаписываются.

Обновлятор предназначен для конфигурации OMA Another с репозиторием `~/dev.omalauncher-another`; ключ подписи и SDK не входят в магазин.

## OMA Update 2.0 — Spatial Maintenance Center

Обычное обновление: обзор и релизы GitHub. Инструменты разработчика открывают сборку, исходники, сопровождение и журнал. На широком экране используется боковая навигация.

Релиз: существующая авторизация GitHub, один подходящий опубликованный APK, SHA-256, package ID, сертификат подписи, versionCode и семь ARM64 ELF-библиотек. Описание изменений и отмена загрузки доступны. Понижение версии запрещено. Установка требует подтверждения Android.

Локальная сборка: origin/main в отдельном worktree, резервная копия, сборка, тесты приложения и OWL, lint, проверка APK и установка через omalauncher-install. Повторная установка локального APK с тем же versionCode разрешена; downgrade запрещён. Общая блокировка исключает параллельные операции обновления, сборки и установки.

Изменяйте local/owl-ui/oma-update/app.owl.in и исходники помощников; для публикации используйте `python3 tools/repack-oma-update.py`. Проверка воспроизводимости: `python3 tools/repack-oma-update.py --check`.

## 2.1 Spatial Polish
Release checks reuse verified versionCode only for identical asset ID, size and SHA-256; existing 2.0 APK can be reverified locally. The APK is fully reverified before install. Changelog uses a bounded plain-text subset of GitHub Markdown and trusted repository PR numbers. Developer tools use explicit diagnostic/PR/main modes; default is diagnostic. The eight-stage build plan is visible before starting. OMA Update pins Spatial UI 0.6.0; Gallery remains 0.5.0. Resource ZIP is unchanged because helper changes are embedded in OWL, not bundled Python files.

## Release protocol v1 (OMA Update 2.2)

Publish `release.json` alongside the manually signed APK. In OMA Release 1.1 use «Копировать команду release.json» after signing and renaming the APK to OMA-Another-VERSION.apk. The command checks versionName, versionCode, applicationId, pinned certificate and ARM64 ZIP content before writing the metadata. Upload both files to the same draft; publish manually. No key access or automatic publishing.

Schema 1: applicationId, versionName, versionCode, apk (exact name), size (bytes), sha256 (lowercase hex), schema=1. OMA Update checks the GitHub digest of the metadata file and its match to APK asset metadata. This is a preflight hint only, never substitutes for actual APK verification. Legacy tags can provide source-only hints; unknown or malformed metadata falls back to manual download and verification. Existing releases are not changed.

Git snapshots are cached per ref (5 minutes, 60-second retry on error), with a bounded refresh budget. The embedded dashboard supersedes the old packaged read-only repository helper; resource ZIP is unchanged. Cached release notes are normalized when read. No change to Spatial 0.6.0 or other apps.
