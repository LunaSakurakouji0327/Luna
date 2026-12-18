# Luna Desktop Pet

[中文说明](README.md)

Sakurakouji Luna (from *Tsuki ni Yorisou Otome no Sahou*) living on your computer desktop.

- She answers you in Japanese, with a Chinese translation shown underneath.
- She speaks in her own voice, and her expression changes with her mood.
- You can type, talk to her through a microphone, or show her pictures.
- Everything runs on your own computer: no internet connection, no account, no payment.

---

## Contents

1. [Which edition should I choose?](#1-which-edition-should-i-choose)
2. [What computer do I need?](#2-what-computer-do-i-need)
3. [Installation, step by step](#3-installation-step-by-step)
4. [How to use](#4-how-to-use)
5. [Common problems](#5-common-problems)
6. [Uninstall](#6-uninstall)
7. [Notice](#7-notice)

---

## 1. Which edition should I choose?

This repository contains three editions, one per folder. **You only need to install one of them.**

| | Full Edition | Lite Edition | Special Edition |
|---|---|---|---|
| Folder name | `LunaPet` | `Luna_Lite` | `Luna_SpecialEdition` |
| Luna's voice | One voice model for each of 7 moods | One voice model shared by all 7 moods | One voice model |
| Talks to you on her own | Yes (see section 4) | No | No |
| Download size | about 13.1 GB | about 11.5 GB | about 11.5 GB |
| Disk space after installing | about 18.2 GB | about 16.3 GB | about 16.3 GB |
| Best for | People who want every feature | First-time users, or limited disk space | A special edition |

Features in all three editions:

- Chat: answers in Japanese with a Chinese translation
- Voice: Luna reads her answers out loud
- Expressions: her face changes with her mood
- Outfits: 7 outfits to choose from
- Voice input: speak into your microphone and your words are sent to her as text
- Call mode: like a phone call, you say something and she answers, no buttons needed; start talking while she speaks and she stops to listen
- Hide: tuck her into the system tray with one click and bring her back any time
- Game mode: before gaming, unload her models with one click to give the graphics memory back to the game; the window stays
- Pictures: send her a picture or a screenshot and she comments on it
- Action descriptions: her lines come with small actions, such as (turns her face away, ears turning slightly red)
- Long-term memory: she remembers things you tell her
- Lover mode

**Not sure which one? Choose the Lite Edition.** It has almost the same features and needs much less space.

Note: Luna speaks Japanese, and her translations and menus are in Chinese. You can type to her in Chinese or Japanese.

---

## 2. What computer do I need?

| Item | Requirement |
|---|---|
| System | Windows 10 or Windows 11 (64-bit) |
| Graphics card | **NVIDIA graphics card with 12 GB of video memory or more** (for example RTX 3060 12GB, RTX 4070, RTX 5070). AMD or Intel graphics and Mac computers will not work |
| Graphics driver | Update to the latest version |
| Memory (RAM) | 16 GB or more |
| Disk | About 35 GB of free space while installing (after you delete the downloaded packs, only the size in the table above remains) |
| Microphone | Optional. Only needed for voice input and call mode |

**How to check your graphics card:** press `Ctrl + Shift + Esc` to open Task Manager, click "Performance" on the left, then "GPU". The card's name is at the top right, and "Dedicated GPU memory" is its video memory.

---

## 3. Installation, step by step

The steps below install the **Lite Edition** as an example. For the Full or Special Edition the steps are exactly the same; only the files you download in step 2 and the folder name are different.

### Step 1: Install 7-Zip (a free unzip program)

1. Open the 7-Zip website: https://www.7-zip.org
2. In the first row of the table, the one that says "64-bit Windows x64", click **Download**.
3. Double-click the downloaded file, click **Install**, wait until it finishes, then click **Close**.

Skip this step if 7-Zip is already installed.

### Step 2: Download Luna

1. Open the download page: **https://github.com/LunaSakurakouji0327/Luna/releases/latest**
2. Scroll down to the **Assets** section. It lists all the files; click a file name to download it.
3. **Download only the files for the edition you chose.** Do not download the files of the other editions:

| Your edition | Files to download |
|---|---|
| Lite Edition | `Luna_Lite.zip`<br>`common.7z.001` to `common.7z.006` (6 files)<br>`Lite_models.7z` |
| Full Edition | `LunaPet.zip`<br>`common.7z.001` to `common.7z.006` (6 files)<br>`Full_models.7z.001` and `Full_models.7z.002` |
| Special Edition | `Luna_SpecialEdition.zip`<br>`common.7z.001` to `common.7z.006` (6 files)<br>`SE_models.7z` |

For example, **if you only want the Lite Edition**, download only the 8 files in the first row: `Luna_Lite.zip`, every `common.7z.0xx` file, and `Lite_models.7z`. Ignore `LunaPet.zip`, `Full_models` and `SE_models`.

Please note:

- `common` is the part shared by all three editions (the voice engine and the language model). It is split into 6 files. **You need every one of them; if one is missing, nothing can be unpacked.**
- The files are large and take a while to download. **Do not rename them.**

### First: what is a split archive? (Please read this whole part)

`common` is too big to fit in one file, so it has been cut into 6 pieces: `common.7z.001`, `common.7z.002`, and so on up to `common.7z.006`. The Full Edition's `Full_models.7z.001` and `Full_models.7z.002` work the same way.

- **Together the pieces make one complete archive.** A single piece cannot be opened on its own and is useless by itself.
- **You do not need to "join" them yourself.** When 7-Zip unpacks the first piece (`.001`), it automatically continues with `.002`, `.003` and so on. Joining and unpacking happen in one step.
- Do not use the unzip feature built into Windows; it cannot open `.7z` files. Use the 7-Zip you installed in step 1.
- Do not try to unpack `.002` or any later piece. Only use `.001`.

So that 7-Zip can join every piece, check these four things:

1. **Every piece has finished downloading.** None may be missing. Each file must show as finished in your browser's download list; a file that is still downloading has `.crdownload` or `.partial` at the end of its name.
2. **All pieces are in the same folder.**
3. **Not a single letter of the file names has changed.** If you download the same file twice, the browser renames it to something like `common.7z (1).001`. Delete the extra copy, or rename it back to `common.7z.001`.
4. **The sizes are right.** Right-click a file, choose "Properties", and look at "Size":

| File | Correct size |
|---|---|
| `common.7z.001` to `common.7z.005` | 1.85 GB each (1,992,294,400 bytes) |
| `common.7z.006` | 1.80 GB (1,939,126,457 bytes) |
| `Full_models.7z.001` | 1.85 GB (1,992,294,400 bytes) |
| `Full_models.7z.002` | 171 MB (180,025,389 bytes) |

If you only see `common.7z` and not the `.001` at the end: at the top of the folder window, click "View", then "Show", and tick "File name extensions" (on Windows 10: "View", then tick "File name extensions").

If 7-Zip shows an error while unpacking, such as "Unexpected end of archive", "Data error" or "Cannot open the file as archive", one of the pieces did not download completely. Compare the sizes with the table above, download the wrong piece again, and unpack again.

### Step 3: Unpack the program

1. Open "This PC", go to drive D (use drive C if you have no drive D), right-click an empty area, choose "New" then "Folder", and name it `Luna`.
   - The folder path **should not contain Chinese characters or spaces**. `D:\Luna` is good; something like `D:\New folder\my luna` may cause errors.
2. Drag the downloaded `Luna_Lite.zip` into `D:\Luna`.
3. Right-click `Luna_Lite.zip`, choose "7-Zip", then "Extract Here".
   - On Windows 11, if you do not see "7-Zip" in the right-click menu, first click "Show more options" at the bottom.
4. There is now a `Luna_Lite` folder inside `D:\Luna`.

### Step 4: Unpack the voice and the models

1. Drag **all** the downloaded `common.7z.0xx` files and `Lite_models.7z` into the `D:\Luna\Luna_Lite` folder.
2. Right-click `common.7z.001`, choose "7-Zip", then "Extract Here".
   - **Only do this for the `.001` file.** 7-Zip reads the other parts automatically.
   - This takes a few minutes. Wait for the progress bar to finish.
   - If there is an error, go back to "What is a split archive?" above and check each point.
3. Right-click `Lite_models.7z`, choose "7-Zip", then "Extract Here".

When you are done, the `D:\Luna\Luna_Lite` folder should contain:

```
app
engine
llm
models
skins
voice_models
config.json
README.md
启动露娜.bat
调试启动(看报错用).bat
```

(plus the packs you downloaded).

### Step 5: Start Luna

1. Double-click `启动露娜.bat` (this means "Start Luna").
2. Luna appears in the bottom-right corner of your screen, with a message saying she is waking up. **The first start takes 1 to 4 minutes.** Please be patient; later starts are much faster.
3. When the waking-up message disappears, you can talk to her.

If a blue window says "Windows protected your PC": click "More info", then "Run anyway".
If a firewall message appears: click "Allow". Luna only communicates inside your own computer and does not connect to the internet.

### Step 6: Delete the packs (optional)

Once everything works, you can delete the `.7z` and `.zip` files in the folder. This frees about half of the space.

**From now on, just double-click `启动露娜.bat` to start Luna.** To make a desktop shortcut, right-click it and choose "Send to", then "Desktop (create shortcut)".

---

## 4. How to use

### Talking to her

- **Typing:** type in the box under the dialog and press Enter. Chinese and Japanese both work.
- **Actions:** write your actions in brackets, for example `（摸了摸露娜的头）今天辛苦了` ("(pats Luna's head) Thanks for today"). She reacts to the action.
- **Voice input:** click the **microphone button** to the right of the input box and start speaking. Click it again when you are done, or simply pause for 2 seconds. Your words are turned into text and sent to her.
- **Call mode:** click the **phone button**, then just talk; no more buttons. When you pause, she answers; when she finishes, she listens again. Click the phone button again to hang up. She does not mistake her own voice for yours.
- **Interrupting her:** in call mode, just start talking while she is speaking. She stops right away and listens (no need to wait until she finishes). With speakers, the program learns how loud her own voice is in your microphone, so she does not interrupt herself; with headphones it is most sensitive. If your speakers are so loud that she cannot be interrupted, press `Esc` to stop her. Outside call mode, clicking the microphone button also stops her first. To change how easily she is interrupted, open `config.json` with Notepad and change `"barge_in": 2.0`: higher (for example 3) = harder, lower (for example 1.5) = easier, `0` = never.
- **Showing her a picture:** click the **picture button** and choose an image; or take a screenshot and press `Ctrl + V` in the input box; or drag an image file onto Luna. Then type what you want to say and press Enter (pressing Enter without typing also works).

### The window

- **Move:** drag Luna.
- **Resize:** drag the small triangle at the bottom-left or bottom-right corner of the dialog, or hold `Ctrl` and turn the mouse wheel.
- **Sound on/off:** the **speaker button** at the top right of the dialog.
- **Hide:** the **— button** at the top right of the dialog tucks Luna into the system tray at the bottom right of the screen (a small round icon with 「露」 on it; if you cannot see it, click the `^` on the right of the taskbar). **Click the icon** to bring her back; right-click it to show, hide or quit. While hidden she keeps working, and what she says pops up as a notification.
- **Game mode:** right-click → 🎮 游戏模式 (Game mode); it is also in the tray icon's menu. Luna unloads her models from the graphics card and gives all of that memory back to your game (about 8.6 GB). The window and the conversation stay; while in game mode she only says she is resting. Click it again when you finish and she wakes up again: about 10 seconds on an SSD, 2–3 minutes if Luna is installed on a hard disk or USB drive. Hiding only hides the window and the models stay on the graphics card, so **use game mode before playing a demanding game**.
- **Quit:** the close button at the top right of the dialog, or right-click and choose 退出 (Quit).

### Right-click menu

Right-click Luna to open the menu (the menu is in Chinese):

| Menu item | What it does |
|---|---|
| 恋人模式 (Lover mode) | Luna treats you as her lover and shows her feelings more openly |
| 长期记忆 (Long-term memory) | View or delete what Luna remembers about you |
| 换衣服 (Change outfit) | Choose one of 7 outfits |
| 动作描写 (Action descriptions) | Turn her small actions on or off |
| 通话模式 (Call mode) | Same as the phone button |
| 清空本次对话 (Clear this conversation) | She forgets this conversation (long-term memory is kept) |
| 🎮 游戏模式 (Game mode) | Unload the models to free graphics memory for games; click again to reload (about 10 seconds) |
| 窗口置顶 (Always on top) | Keep Luna above other windows |
| 语音 (Voice) | Turn her voice on or off |
| 恢复默认大小 (Default size) | Reset the window size |
| 隐藏到托盘 (Hide to tray) | Same as the — button |
| 退出 (Quit) | Close Luna |

### Full Edition only: she talks to you on her own

In the Full Edition, Luna looks at the time and at what you are doing on your computer, and starts conversations herself. For example:

- If you are still at the computer at mealtime, she asks why you have not gone to eat.
- If you are still using the computer late at night, she asks why you are staying up.
- When you come back after a while, she welcomes you back; if you have been at the computer too long, she tells you to rest your eyes.
- After you have been in a game, a video or a code editor for a while, she makes a comment.
- Every 15 minutes she takes a look at your screen and says something about what you are doing. The screenshot is only used in your computer's memory; **it is never saved or uploaded**.

She waits at least 20 minutes between such comments and does not interrupt you while you are typing or chatting. To stop it: right-click and choose 免打扰 (Do not disturb). To stop only the screen looking: right-click and untick 偷看屏幕 (Peek at screen).

---

## 5. Common problems

**After double-clicking `启动露娜.bat`, a black window says some files are missing**
Some pack has not been unpacked into this folder yet. The window tells you which file to unpack. Follow step 4 of section 3 again.

**Unpacking `common.7z.001` fails, or 7-Zip cannot find the next part**
One of the `common.7z.0xx` files is incomplete, is not in the same folder, or was renamed. Download that file again, put all of them together, and try again.

**The "waking up" message never goes away**
The first start can take up to about 4 minutes (longer if the computer uses a hard disk instead of an SSD). If it takes more than 10 minutes: right-click and choose 退出 (Quit), then double-click `调试启动(看报错用).bat` ("debug start"). A black window shows what went wrong.

**There is no sound**
Check the speaker button at the top right of the dialog and your computer's volume. Right after starting, the voice engine is still getting ready, so the first one or two lines may be silent.

**She cannot hear me**
Open Windows "Settings", then "System", then "Sound", and under "Input" choose the microphone you are using. Then open "Settings", "Privacy & security", "Microphone", and make sure "Let desktop apps access your microphone" is on.

**The computer becomes slow, or Luna fails to start because of video memory**
Close games, video editors and other programs that use the graphics card, then start Luna again. If that does not help, open `config.json` in the edition folder with Notepad, change `"vision": true` to `"vision": false` (this turns off picture viewing and saves about 1 GB of video memory), save, and start Luna again.

**Can I run two editions at the same time?**
No. There is not enough video memory for two Lunas.

**My antivirus blocked or deleted a file**
Add Luna's folder to your antivirus program's trusted list, then unpack again. All of the program code is public in this repository.

**Where is my chat history stored?**
In the edition folder: the chat history is `logs\chat.log` and the long-term memory is `memory.json`. They are only stored on your own computer. To erase them, quit Luna and delete these two files.

**What does she call me?**
In the action descriptions she calls you 朝日 (Asahi). To change it, open `config.json` with Notepad, change `朝日` in `"user_name": "朝日"` to the name you want, save, and start Luna again.

---

## 6. Uninstall

Right-click Luna and choose 退出 (Quit), then delete the whole edition folder (for example `D:\Luna\Luna_Lite`). Luna does not install anything into your system and does not change the registry.

---

## 7. Notice

- This is an unofficial fan-made project. It has no connection with *Tsuki ni Yorisou Otome no Sahou* or its publisher.
- All rights to the character, artwork and voice belong to their original owners.
- For personal, non-commercial use only. Do not use Luna's voice to impersonate anyone or to create misleading content.
