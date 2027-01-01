# NUBO Studio 1.0.0 for desktop

Each installer includes the local server and a private Python runtime. You need a modern desktop browser. You can use the basic editor offline.

| Computer | Installer | Installed location |
| --- | --- | --- |
| Windows x64 | `NUBO-Studio-1.0.0-Windows-x64.exe` | Current user's Programs folder |
| Mac with Apple silicon | `NUBO-Studio-1.0.0-macOS-arm64.pkg` | `/Applications/NUBO Studio.app` |
| Mac with an Intel processor | `NUBO-Studio-1.0.0-macOS-x86_64.pkg` | `/Applications/NUBO Studio.app` |

These installers are unsigned. The macOS application has a local ad hoc signature without Apple notarization. Windows SmartScreen or macOS Gatekeeper may warn or block installation. If your device policy prevents installation, use the [Python version](../README.md) instead.

## Using Studio

1. Install the package for your computer and open **NUBO Studio** from the Start menu or Applications.
2. Keep the small launcher window open. It starts the editor on a free port on `127.0.0.1`. If the browser tab does not appear, click **Open Studio** or copy the address into your browser.
3. Choose **EN** or **RU**. Use your own audio and lyrics, then save an editable `.nbo` project. Browser downloads go to your usual download location.
4. Save your changes before clicking **Quit** or closing the launcher. Closing just the browser tab leaves the local server running. The local address can change on each launch.

The basic edition includes manual timing, assisted cue placement, stereo vocal reduction and KFN export from MP3 and supported PCM WAV audio. It omits model weights, speech recognition, stem separation and optional audio codecs. See [Audio setup](audio.md) for these features in the Python edition.

## Установка и выход

Выберите установщик из таблицы для своего компьютера. На Mac тип процессора указан в меню Apple → «Об этом Mac». Установщики без подписи издателя, приложение для macOS не прошло нотариальную проверку Apple. Если система блокирует установку, воспользуйтесь [версией на Python](../README.ru.md).

Запустите **NUBO Studio** и оставьте небольшое окно программы открытым. Если вкладка не появилась, нажмите **Открыть Студию** или скопируйте адрес из окна в браузер. В редакторе можно переключаться между **RU** и **EN**. Перед выходом скачайте проект в формате `.nbo`. Для остановки локального сервера нажмите **Выйти** или закройте окно запуска.

В базовой сборке есть разметка текста, приглушение голоса в стереозаписи и экспорт KFN из MP3 или поддерживаемого PCM WAV. Распознавание речи, разделение дорожек и дополнительные кодеки доступны отдельно в версии на Python.

## Building from source

Use a clean checkout on the target operating system and Python 3.12 with Tcl/Tk. Run the commands from the repository root. Use the same interpreter architecture as the target. On Windows install Inno Setup 6.3 or later in the 6.x series, including its Russian translation. On macOS install the Xcode Command Line Tools.

```sh
python -m venv .venv
# Windows PowerShell
.venv\Scripts\python.exe -m pip install PyInstaller==6.16.0
.venv\Scripts\python.exe desktop/build.py
# macOS
.venv/bin/python -m pip install PyInstaller==6.16.0
.venv/bin/python desktop/build.py
```

Use `python3` for the first command on Macs where Python is available by that name. The build checks the editor asset list, freezes the launcher, runs the bundled executable with `--smoke-test` and writes the installer to `dist/installers/`. The smoke test checks the local page, static assets and export of a short silent WAV to KFN. It exits without opening a browser.

To test the launcher from source, run `python desktop/launcher.py --smoke-test`. Omit the flag to open the browser.

The **Build desktop installers** workflow runs manually from the Actions tab. It builds on Windows x64 and on each Mac architecture separately. Download the three Actions artifacts and extract the installers. The workflow has read-only repository access and does not publish releases.
