# Яндекс Музыка (Android) — мобильная ветка

Сборочный пайплайн и патчи для Android-версии Яндекс Музыки (база **2026.12.3**).

![cover](yaicon.png)

> [!NOTE]
> Это **мобильная ветка** (`Mobile`). Десктопная версия находится в ветке [master](../../tree/master).

## Совместимость по версиям Android

| Версия Android | API | Статус | Примечания |
|---|---|---|---|
| **Android 12L–14** | 32–34 | Основной диапазон | Исходный `minSdkVersion` базового APK 2026.12.3 — 24 |
| **Android 15** | 35 | Поддерживается | При наличии Android SDK `build-tools >= 35.0.0` применяется `zipalign -P 16` (16 KB page alignment) |
| **Android 8.0–11** | 26–31 | Экспериментально | Доступно при `MIN_SDK=26` (по умолчанию), но возможны `NoSuchMethodError` / `NoClassDefFoundError` на вызовах API 27–32 |
| **Android 7.0–7.1** | 24–25 | Только без `MIN_SDK` | Доступно при `MIN_SDK=24` или пустом значении |

## Требования

- **Java 17+** (для `apktool 3.x`)
- **Python 3.10+** (используется только стандартная библиотека)
- Инструменты сборки (`APKEditor-1.4.9.jar`, `apktool_3.0.3.jar`, `uber-apk-signer-1.3.0.jar`) — загружаются автоматически скриптами `scripts/download-tools.sh` / `scripts/download-tools.ps1`
- Опционально (рекомендуется для Android 15): **Android SDK Build-Tools >= 35.0.0** (`zipalign` и `apksigner` в `PATH`) — обеспечивает выравнивание 16 KB (`-P 16`) и передачу паролей через `env:` вместо аргументов командной строки

## Сборка

### Linux / macOS / WSL

```bash
# 1. Скачать инструменты в tools/
./scripts/download-tools.sh

# 2. Собрать APK (принимает .apk, .apks, .xapk, .apkm или папку со сплитами)
KEYSTORE=/path/to/ymmod.jks KS_ALIAS=ymmod ./build.sh ./YandexMusic.apks dist/YandexMusic-mod.apk
```

### Windows (PowerShell 5.1 / 7+)

```powershell
# 1. Скачать инструменты в tools\
.\scripts\download-tools.ps1

# 2. Собрать APK
$env:KEYSTORE = "C:\path\to\ymmod.jks"
.\build.ps1 .\YandexMusic.apks dist\YandexMusic-mod.apk
```

### Параметры сборки

| Переменная / флаг | По умолчанию | Назначение |
|---|---|---|
| `KEYSTORE` / `-Keystore` | — (обязательно) | Путь к `.jks` / `.keystore` / `.p12` |
| `KS_ALIAS` / `-KsAlias` | `ymmod` | Алиас ключа подписи |
| `KS_PASS` | запрос вручную | Пароль хранилища ключей |
| `KS_KEY_PASS` | `= KS_PASS` | Отдельный пароль приватного ключа |
| `MIN_SDK` / `-MinSdk` | `26` | Значение `minSdkVersion` в `apktool.yml` (пустое значение оставляет исходный `24`) |
| `SKIP_QUALITY_PATCHES=1` / `-SkipQualityPatches` | `0` | Пропустить патчи принудительного `LOSSLESS` (мапперы качества), если сервер не отдаёт FLAC |
| `STRICT_TARGETS=1` / `-StrictTargets` | `0` | Прервать сборку, если целевой `.smali` не найден в декодированном APK |
| `JAVA_HEAP` / `-JavaHeap` | `4g` | Лимит памяти JVM (`-Xmx`) |
| `KEEP_WORK=1` / `-KeepWork` | `0` | Не удалять временную директорию после сборки (для отладки) |

## Что исправлено для стабильности и установки

- **Патчи по сигнатурам (`scripts/prepare-apk.py`)**: цели находятся по содержимому smali во всех `smali*`-каталогах и патчатся на месте (идемпотентно) — Plus-флаги `hasPlus`/`hasMusicSubscription`, пустые списки `donations`/`promotions` (skeleton-blocks), блокировка телеметрии `NetworkEndpoints` на `https://127.0.0.1:9/...`, принудительный `LOSSLESS` в мапперах качества, обход Passport-проверки подписи (`Internal error, application signature mismatch`), отключение аудио-промо `ListeningPromo` (парсер конфига возвращает `null`), смена типа аккаунта `passport_account_type` на `com.yandex.passport.sso` в `res/values/strings.xml`. `--strict-targets` прерывает сборку, если цель не найдена; старые оверлеи из `patches/` для 2026.09.4 удалены.

- **Очистка метаданных сплитов и конфликтующих permission (`scripts/prepare-apk.py`)**: после merge сплитов удаляются остаточные `android:isSplitRequired`, `requiredSplitTypes`, `splitTypes`, `com.android.vending.splits*`, `com.android.vending.derived.apk.id` и `res/xml/splits0.xml` (устраняет `INSTALL_FAILED_MISSING_SPLIT`). Объявления `<permission>` из пространства `com.yandex.permission.*` (например `READ_CREDENTIALS`) удаляются при сохранении `<uses-permission>` — иначе установка рядом с Яндекс Ключом падает с `INSTALL_FAILED_DUPLICATE_PERMISSION`.
- **Безопасная правка `apktool.yml`**: корректно обновляется `minSdkVersion` как в кавычках (`'32'`), так и без них, на всех ОС (без поломки BSD `sed` на macOS и без повреждения YAML).
- **Проверка упаковки итогового APK (`--check-apk`)**: автоматически проверяется, что `resources.arsc` хранится без сжатия (`STORED` — требование Android 11+ / `Failure [-124]`), отсутствуют остаточные `splits0.xml` и выводятся присутствующие ABI (`lib/*`).
- **Поддержка `.apks` / `.xapk` / `.apkm`**: архивы автоматически распаковываются и собираются через `APKEditor`.
- **Выравнивание и подпись**: при наличии `zipalign` + `apksigner` выполняется выравнивание `-P 16` (с fallback на 4 KB) и подпись `v1+v2+v3` с проверкой `apksigner verify`.

## Установка и обновления

1. Перед первой установкой удалите оригинальное приложение Яндекс Музыки — из-за другой подписи обновление поверх него завершится ошибкой `INSTALL_FAILED_UPDATE_INCOMPATIBLE`.
2. Для последующих обновлений мода без потери данных используйте один и тот же keystore.
3. Конфликт с установленным Яндекс Ключом (`INSTALL_FAILED_DUPLICATE_PERMISSION`) обрабатывается автоматически: объявление `com.yandex.permission.READ_CREDENTIALS` удаляется из манифеста при сборке.

## Диагностика сбоев

```bash
# Проверка resources.arsc (должен быть Stored)
unzip -lv dist/YandexMusic-mod.apk | grep resources.arsc

# Проверка выравнивания 16 KB (Android 15)
zipalign -c -P 16 -v 4 dist/YandexMusic-mod.apk

# Проверка размера страницы и логов краша на устройстве
adb shell getconf PAGE_SIZE
adb logcat -b crash
```

## Проверка и тесты (CI)

Workflow `.github/workflows/mobile-ci.yml` проверяет окончания строк (LF), синтаксис `bash -n`, `shellcheck`, валидность `patches/`, отсутствие бинарных/ключевых артефактов и запускает unit-тесты:

```bash
python3 -m unittest discover -s tests -p "test_*.py" -v
```

## Подпись релизных сборок

```text
Сертификат: CN=Yandex Music Mod
SHA-256: 0103fab0aac96301094f41fbd058555cf1755ab9dea65063feebbb0f109683b5
Действителен до: февраля 2054
```

SHA-256 текущего релизного APK: `ff86a0c1e9971cd55622682d7dccad96bdbd8a6133d0506d2e7eae9a85a77bc8`