---
name: english-video
description: 把一条功能做成 40–65 秒英文宣传片：写英文剧本、用系统英文语音配音、渲染 1080p MP4、右上角打 AI 合成标识，最后给出标题和简介草稿。用户说"做个英文视频""把这条发 YouTube"时用。
---

# 英文宣传片

## 什么时候用

用户要一条英文的、能直接发 YouTube 的功能短片（30–90 秒），内容是讲清一个功能做了什么、边界在哪。

## 怎么做

1. 先定三句话：这条片子回答什么问题、给谁看、看完要记住哪一句。写在片子目录的 `facts.md` 里。
2. 建片目录，写 `film.json`：`look` 用 `software`，`voice.narrator` 写 `zira`（Windows 自带 en-US 语音），每句旁白不超过 12 个单词。
3. 字卡文字也用英文，一条不超过 6 个词；中文只留在真实截图里。
4. 配音：`C2V_TTS_CMD` 指向 `tts2.exe`，它按 `<out.wav> <voice> <rate>` 调用、文本从 stdin 按 UTF-8 读。
5. `build` → `stills` 抽三张看画面 → `check` → `film` 渲染。
6. 渲染完自己用 ffmpeg 打 AI 标识（Windows 上 skill 自带 drawtext 找字体容易失败，直接用 `-filter_script:v`，字体写 `C\:/Windows/Fonts/simhei.ttf` 的转义形式），抽一帧确认右上角有字。
7. 交付：MP4 + 英文标题 + 简介（带仓库地址 + "AI-generated" 声明）。

## 边界

- 不做真人出镜、不配音色不定的多角色；一条片子一个声线。
- 真实界面截图不翻译、不重画，标一句 "real screenshot"。
- 时长超过 90 秒要拆成两条，别硬塞。

## 产出

`films/<片名>/out/<片名>.mp4`，以及同目录的 `title.txt`、`description.txt`。
