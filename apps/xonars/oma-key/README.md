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
