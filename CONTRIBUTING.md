# Contributing to NUBO Studio / Как участвовать в разработке

We welcome reports, documentation fixes and code changes in English or Russian.

Можно сообщать об ошибках, править документацию и предлагать изменения кода по-русски или по-английски.

## Report a problem or idea / Сообщить о проблеме или идее

[Search issues / Поиск обращений](https://github.com/bogdanspn1/nubo-studio/issues) · [Bug report / Ошибка](https://github.com/bogdanspn1/nubo-studio/issues/new?template=bug_report.yml) · [Feature request / Предложение](https://github.com/bogdanspn1/nubo-studio/issues/new?template=feature_request.yml) · [Roadmap / Планы](ROADMAP.md)

Try the built-in silent example first. Describe the exact steps, version, operating system, language and browser or runtime. For timing issues, include the cue's start, end and playback position in milliseconds. For export issues, include the container, codec if known and the target format.

Сначала попробуйте встроенный пример без звука. Укажите шаги, версию, ОС, язык и браузер или среду запуска. Для ошибок подсветки нужны начало и конец слога и позиция воспроизведения в миллисекундах. Для экспорта укажите формат исходной записи, известный вам кодек и выбранный формат результата.

**Keep media private.** NBO and KFN files embed audio. Generated silence and invented text are enough for most tests. Remove filenames, local paths, credentials and personal data from screenshots and error messages. Avoid posting sensitive security details in public issues.

**Берегите личные данные.** В NBO и KFN встроен звук. Для большинства проверок подойдут сгенерированная тишина и вымышленный текст. Уберите имена файлов, пути, секреты и личные данные со снимков экрана и из сообщений об ошибках. Не раскрывайте подробности уязвимостей в открытых обсуждениях.

## Triage / Разбор обращений

1. **Identify the edition.** Separate browser demo, local Python server, desktop app and SDK cases. Check whether the feature requires [optional audio tools](docs/audio.md).

   **Уточните версию.** Различайте демо, локальный сервер, настольное приложение и SDK. Проверьте, нужны ли [дополнительные аудиоинструменты](docs/audio.md).
2. **Reproduce with minimal data.** Record the version and observed result. If a report is unclear, ask for the one missing detail that would change the diagnosis. Link duplicates to the original issue and carry over new clues.

   **Повторите на простом примере.** Запишите версию и результат. Запросите недостающую деталь, которая поможет установить причину. Для повтора укажите исходное обращение и перенесите туда новые сведения.
3. **Assess impact.** Review potential data loss, privacy problems and broken save or reopen flows first. For regressions, identify the last working version. For feature requests, collect concrete use cases, workarounds and a testable outcome before changing the [roadmap](ROADMAP.md).

   **Оцените последствия.** Сначала рассмотрите риск потери или раскрытия данных и сбои сохранения или открытия проекта. При регрессии уточните последнюю рабочую версию. Для предложений соберите сценарии, обходные решения и проверяемый результат перед изменением [планов](ROADMAP.md).
4. **Record the decision.** Explain what was reproduced, what remains uncertain and which test covers the fix. Link the change and identify the build in which the reporter can verify it, when available.

   **Запишите решение.** Укажите, что удалось повторить, какие вопросы остались и какой тест проверяет исправление. Дайте ссылку на изменение и укажите доступную для проверки сборку, когда она появится.

## Change and test the code / Изменения и проверка

- The editor and full-screen preview live in `player/`. No frontend build is required. Keep English and Russian controls, errors and accessible names in sync.

  Редактор и полноэкранный просмотр находятся в `player/`. Сборка интерфейса не нужна. Проверяйте обе локали, включая ошибки и подписи для программ экранного доступа.
- Keep the base server usable with the Python standard library. Import optional codecs and ML packages only when needed.

  Базовый сервер должен работать со стандартной библиотекой Python. Загружайте дополнительные кодеки и пакеты машинного обучения по мере необходимости.
- For format changes, update the [NBO specification](docs/nbo.md) and test a save and reopen cycle, malformed input and compatibility with both SDKs.

  При изменении формата обновите [описание NBO](docs/nbo.md). Проверьте сохранение и повторное открытие, неверные данные и совместимость с обоими SDK.

Run the base tests from the repository root. Repeat without `-S` in an environment with NumPy to include signal processing.

Запускайте тесты из корня репозитория. Для дополнительных проверок обработки звука повторите запуск без `-S` в окружении с NumPy.

```sh
python -S -m unittest discover -s tests -v
python -m unittest discover -s tests -v
```

For SDK changes, run the two suites against generated examples. Both commands use source files in this checkout.

При изменениях SDK проверьте обе версии на сгенерированных примерах. Команды используют исходники из текущей копии репозитория.

```sh
python -m unittest tests.test_python_sdk
node --test sdk/js/test.mjs
```

For a pull request, state what changed, how you checked it and which checks you skipped. Include only contributions you can provide under the [MIT license](LICENSE).

В запросе на включение изменений опишите результат, проведённые и пропущенные проверки. Добавляйте только материалы, которые можете предоставить на условиях [лицензии MIT](LICENSE).

## Suggested review routine / Рекомендуемый порядок проверок

| When / Когда | Check / Что проверить |
| --- | --- |
| During issue review / При разборе обращений | Review new reports and reopened regressions. Record evidence on the issue. / Разобрать новые обращения и повторные сбои. Записать результат в обсуждении. |
| Monthly / Раз в месяц | Review GitHub Actions updates proposed by Dependabot, workflow permissions, scheduled test results and install instructions on a clean checkout. / Проверить предложенные Dependabot обновления GitHub Actions, права рабочих процессов, результаты плановых тестов и инструкции на чистой копии проекта. |
| Before each release / Перед каждым выпуском | Run the checklist below on the candidate commit. Record the OS, architecture, browser and any gaps in coverage. / Пройти список ниже на выбранном коммите. Зафиксировать ОС, архитектуру, браузер и пропущенные проверки. |
| After each release / После каждого выпуска | Compare linked files and checksums with the tested build. Check demo and documentation links. Relate incoming regressions to the affected version. / Сверить файлы и контрольные суммы с проверенной сборкой. Проверить ссылки на демо и документацию. Привязать новые регрессии к затронутой версии. |

### Release checklist / Проверка выпуска

- [ ] **Demo and local editor.** In both languages, play the silent example, toggle full screen, pause, seek back and verify all four cues. Save an NBO in the demo and reopen it locally.

  **Демо и локальная версия.** На обоих языках запустите пример, откройте полный экран, поставьте на паузу и перемотайте назад. Проверьте все четыре метки. Откройте локально проект NBO, сохранённый в демо.
- [ ] **Exports.** Reopen a draft, finish timing, export KFN locally and compare text and cue times. Check that an invalid project produces a useful error.

  **Экспорт.** Откройте черновик, завершите разметку и экспортируйте KFN локально. Сверьте текст и время меток. Проверьте сообщение об ошибке при открытии повреждённого проекта.
- [ ] **SDKs.** Run the [Python SDK checks](docs/python-sdk.md) and JavaScript SDK tests. Compare the same generated file at cue boundaries, inside a pause and after seeking.

  **SDK.** Запустите [проверки SDK Python](docs/python-sdk.md) и тесты SDK JavaScript. На одном сгенерированном файле сравните результат на границах меток, в паузе и после перемотки.
- [ ] **Desktop.** Check the [Windows, Apple silicon and Intel Mac builds](docs/desktop.md), run `--smoke-test` and check launch, browser reopening and quit without a separately installed Python.

  **Установщики.** Проверьте [сборки для Windows и Mac с Apple silicon и Intel](docs/desktop.md), выполните `--smoke-test`. Проверьте запуск, повторное открытие браузера и выход без отдельной установки Python.
- [ ] **Distribution.** Compare versions and filenames across documentation and build outputs. Check archives for unintended recordings, credentials and model files. List known limitations in the release notes.

  **Комплектация.** Сверьте версии и имена файлов в документации и результатах сборки. Убедитесь, что в архивах нет посторонних записей, секретов и файлов моделей. Перечислите известные ограничения в описании выпуска.
