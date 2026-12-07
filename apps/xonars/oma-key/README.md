# OMA Key

Автор оригинала: [Xonars](https://github.com/Xonars/dev.omalauncher-widgets-another).

Лицензия MIT. Локальный менеджер подписи APK, версия 0.1.0. Выберите распакованный подписанный CI APK, проверьте package ID, версию и сертификат, подтвердите подпись, введите пароль в терминале. При первом запуске для пакета создаётся отдельный PKCS12; далее используется тот же ключ. Подписанный APK сохраняется отдельно в ~/APK/OMA-Key/. Установка только по отдельному действию через Android. Не изменяет исходные APK, OMA Studio и ключ лаунчера.

Ключи: ~/.local/share/oma-key/keys/<package>/signing.p12 + identity.json. Хранить защищённую резервную копию обоих файлов. Пароли не сохраняются. Linux-окружение одного UID не изолирует ключи от всех других программ. Поддерживаются подписанные одно-подписантные APK до 512 МиБ, не split APK/APKS/XAPK. SDK Build Tools должен быть установлен. Не поддерживается импорт старых ключей, смена ключа, подпись лаунчера, автоматическая загрузка CI ZIP или получение сертификата установленной Android-версии. Android проверяет совместимость подписи и versionCode; приложение не удаляет ничего автоматически. При переходе со случайной CI-подписи может потребоваться однократное удаление после резервной копии данных.

`preview.png` — предварительный графический макет карточки приложения, не скриншот с устройства; заменить после ручной приёмки.

## 0.1.1
Установка выполняется отдельным процессом и ждёт конечный результат системного установщика до 690 секунд (встроенный мост — до 660 секунд). Статус и текст ошибки сохраняются отдельно от проверенной подписи; APK и ключ не меняются. При конфликте подписей или downgrade выводится диагностика. При прерывании результат неизвестен — проверить Android перед повтором. Нужна ручная приёмка на устройстве.

PRoot compatibility: publish regular APK/key files by same-filesystem rename rather than os.link (link2symlink). Check signed output after staging directory cleanup. Existing keys are never replaced; if a prior key is missing, restore the original backup instead of creating a replacement. A missing output can be rebuilt from the original CI APK with the existing key. Root cause on the physical phone still needs confirmation.

## 0.1.2
Distinguish historical signing result from selected APK and current file availability. Show backend version and exact version/code of last result. Publish signed APK as a fresh regular byte copy; for Android handoff always create a fresh verified copy (the workaround already confirmed on the phone). Keys unchanged; missing APK does not create or reset a key. Physical device retest still required.

## 0.1.3 — Studio inbox and combined deployment

Select the Studio incoming APK folder (/sdcard/Download/OMA-Studio, create manually if needed) or any existing folder. Studio 0.2.0 can export directly there through Android's document picker if the folder is accessible in Linux. The preset does not imply provenance: all files still require inspection, explicit package/path confirmation, SHA-256 verification during staging, existing key and interactive terminal password. "Подписать и установить" keeps the signing operation lock through installation and calls the existing verified Android installer only after durable signed result is recorded. Android confirmation remains mandatory when requested. A failed install retains the signed APK and reports the failure; failed signing cannot install. Separate signing and installation remain available. No key changes, automatic signing of shared files, password storage or launcher support. Test on device before acceptance.

## 0.1.4 — Android SAF inbox fix

On Android 11+ the launcher /sdcard bind only shows its own files. Studio exports through Android SAF, so OMA Key cannot assume a direct path to those files. "Импорт APK из Android" opens the existing omalauncher pick command with a unique staging directory, then checks the returned JSON paths, regular APK file/size and copies into ~/APK/OMA-Studio. The inbox shortcut now uses this Linux directory. Choose Download/OMA-Studio in Android and select the APK. No broad storage permission, new launcher APK, key migration or automatic signing. Imported files are not treated as verified CI provenance. Confirm and sign as before. Cancellation does not change the previous signing result. Device test required.

## 0.2.0 — opt-in DevKit
The explicit Enable OMA DevKit action installs the same OWL backend into ~/.local/share/oma-key/devkit.py, with no network, new key or password storage. studio-deploy accepts only a launcher-generated UUID, an exact ecosystem intake filename, and its SHA-256, under the existing operation lock. It requires a pinned existing key (first signing still uses Key UI), validates APK metadata and digest, runs the existing sign/install operations, and writes minimal job-scoped states. No key material, password or raw terminal messages in job status. This is not a security boundary against other Linux programs running as the same user. The launcher/client integration is separate.

## 0.2.1

Studio jobs retain the verified signed APK SHA-256, pinned certificate digest and canonical output filename after signing, including installation failure. The original source SHA-256, package, code and deployment UUID remain bound to the same report. Update the OWL app and explicitly enable DevKit again to install the new helper. No key creation or rotation changes, no passwords or key paths in the receipt. Run `python3 tools/test-oma-key-receipt.py` and `python3 tools/repack-oma-key.py --check` locally; device validation remains required.

## 0.2.2

Add `dev.oma.store` to the explicit Studio DevKit package allowlist. Manual first signing remains required; no changes to keys, passwords, trust or receipt checks. Update OWL app and explicitly Enable OMA DevKit again to replace the installed helper. Test existing-key update of Store 0.1.1 from Studio; regression tests cover Store receipt and reject unknown packages.

## 0.2.3 — Factory sign-only backend

New typed DevKit command `studio-sign JOB FILENAME SHA256 COMMIT BUILD_JOB` accepts only a known package and exact OMA-Build filename matching versionCode, commit prefix and build job. It checks actual source bytes and APK identity, requires an existing pinned key, signs interactively under the same operation lock, verifies output bytes, and writes a job-scoped receipt with mode=sign-only, state=signed, exact source reference, signed digest, certificate and filename. Never calls Android installer. Errors and busy are separate terminal states; no install success claim. Existing studio-deploy and installed receipt contract unchanged. The new helper does not attest Verified build reports; Launcher must check exact Verified catalog before requesting it and Toolchain must independently validate the report/reference before publication. No secret in receipt. Local Linux UID is still the trust boundary. `devkit-capabilities` emits schema 1 with studioSign=true. Update OWL app and explicitly enable DevKit before using new Bridge. UI/Launcher/Publisher integration follows separately; no automatic Pages publication. Test synthetic receipt, invalid inputs, altered bytes, unpinned key, failure and operation lock via `python3 -B tools/test-oma-key-receipt.py`; verify generated OWL via repack --check.

## 0.2.4 — OMA Files

Add `dev.oma.files` to the explicit Studio DevKit package allowlist. First signing still uses Key UI to create the per-package key. Update the OWL app and explicitly enable DevKit again. No change to existing keys, receipts or trust checks.

## 0.2.5 — Terminal local Factory integration (candidate)

Allow exactly dev.oma.terminal in the existing typed Studio sign/deploy requests. Existing pinned per-package identity, digest and APK inspection, operation lock, interactive password and Android installation confirmation remain unchanged. Launcher/Studio restrict Terminal to local Verified candidates; no remote CI intake or Store publishing authority. Update OWL app and explicitly Enable OMA DevKit again; no key regeneration. Generated OWL files synchronized with source. Tests added; device acceptance pending.
