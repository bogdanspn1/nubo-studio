# NUBO Studio roadmap / Планы развития

[Open issues / Открытые обращения](https://github.com/bogdanspn1/nubo-studio/issues) · [Report a bug / Сообщить об ошибке](https://github.com/bogdanspn1/nubo-studio/issues/new?template=bug_report.yml) · [Suggest a feature / Предложить улучшение](https://github.com/bogdanspn1/nubo-studio/issues/new?template=feature_request.yml)

## Scope of 1.0.0 / Что входит в 1.0.0

The baseline covers the English and Russian editor, browser demo, [desktop installers](docs/desktop.md), the local Python server and the Python and JavaScript SDKs. The demo can save an editable NBO. KFN export runs locally. Optional speech recognition and stem separation require [local setup](docs/audio.md).

В базовую версию входят редактор на русском и английском, демо в браузере, [установщики](docs/desktop.md), локальный сервер Python и SDK для Python и JavaScript. В демо можно сохранить проект NBO. Для экспорта KFN нужна локальная версия. Распознавание речи и разделение дорожек требуют [отдельной настройки](docs/audio.md).

## Proposals / Предложения

These ideas are open for discussion. The order may change as reports come in. No release date is assigned to them.

Это темы для обсуждения. Порядок зависит от реальных обращений. Сроки пока не определены.

| Area / Направление | What to try / Что попробовать | How to check / Как проверить |
| --- | --- | --- |
| Timing / Разметка | Shift a selected phrase as a unit. / Сдвигать выбранную фразу целиком. | Move it by 100 ms and back. Preserve each pause and reject overlaps with adjacent phrases. / Сдвинуть на 100 мс и вернуть обратно. Сохранить паузы и предотвратить пересечение с соседними фразами. |
| Rehearsal / Репетиция | Loop a selection with a short lead-in. / Повторять фрагмент с коротким вступлением. | Replay one phrase several times. Highlighting restarts at the same cue without changing saved marks. / Повторить фразу несколько раз. Подсветка каждый раз начинается с той же метки, а разметка проекта не меняется. |
| Accessibility / Доступность | Make cue editing fully usable from the keyboard. / Упростить правку меток с клавиатуры. | Set a cue, fix its end time and return from full screen. Focus stays visible and Space works in text fields. / Поставить метку, исправить время окончания и выйти из полного экрана. Фокус виден, в тексте можно вводить пробелы. |
| Interoperability / Совместимость | Share an [NBO v1](docs/nbo.md) test set across the editor and both SDKs. / Создать общий набор проверок NBO v1 для редактора и двух SDK. | Compare draft handling, duet voices, Unicode, pauses and malformed media lengths using generated files. / На сгенерированных файлах сравнить обработку черновиков, партий дуэта, символов Unicode, пауз и ошибочных размеров вложений. |
| Export / Экспорт | Show what each format will retain before saving. / Показывать перед сохранением, что войдёт в каждый формат. | Compare a project with a cover, clip and vocal reduction against both saved outputs. / Сравнить проект с обложкой, видео и приглушением голоса с результатами экспорта в оба формата. |

## Help choose the next change / Как повлиять на приоритеты

Describe the step that blocks you, your workaround and a way to check the result. If an issue already covers the same task, add your example there. Use invented text and generated sounds. See [Contributing](CONTRIBUTING.md) for the review process.

Опишите, на каком шаге вы застряли, как решаете задачу сейчас и как проверить результат. Если обсуждение уже есть, добавьте свой пример в него. Используйте вымышленный текст и синтетический звук. Порядок разбора описан в [руководстве для участников](CONTRIBUTING.md).
