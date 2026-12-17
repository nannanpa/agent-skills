# scripts 目录说明（现行版 / 探路遗留）

## 现行版（可直接使用，自检清单见 SKILL.md §8）

| 脚本 | 用途 | 通路 |
|---|---|---|
| `douyin_detail.js` | 抖音 detail 接口抓 JSON + 播放直链 | ④ 真浏览器监听 XHR |
| `grab_page_text.js` | 通用正文抓取（真浏览器渲染后取 innerText） | ④ 真浏览器 |
| `kuaishou_fetch.js` | 快手短链 SSR 直出文案/作者/互动数/MP4 | ① 默认抓取 + 短链展开 |
| `hongguo_fetch.js` | 红果分享短链 SSR 内嵌 pageData 直出整剧字段＋MP4（真人/漫剧两形态） | ① 默认抓取 + 短链展开 |
| `_deps.js` | 共享依赖解析：`playwright-core` 标准→WorkBuddy 约定目录两级回落，`PROFILE` 用 os.homedir 拼（可用 `XHS_PROFILE` 覆盖）。所有浏览器脚本 require 它，不硬编码作者本机路径 | 内部模块，勿直接运行 |
| `xhs_login_sms.js` | 小红书本人手机号+验证码登录（一个会话走完）并读笔记 | ④ + 本人登录态 |
| `xhs_read.js` | 复用已保存的小红书会话读笔记 | ④ + 本人登录态 |
| `extract_frames.swift` | 无口播视频抽帧（AVFoundation，无 ffmpeg 依赖） | ⑤ 转写整理 |

## 探路遗留（失败方案，已移出发布包，勿运行）

> **2026-12-17 整理**：下列失败探路脚本与运行残留（`frame_00..09.png`、`aweme_detail.json` 样本）已从本目录移出到本机留档区，**不随技能包分发**。本目录现在只剩"现行版"表内脚本。LESSONS.md 的历史叙述仍提及这些文件名，属留档说明、不影响运行。

| 脚本 | 为什么废弃 | 现行替代 |
|---|---|---|
| `xhs_login.js` | 早期"开有界面窗口等 cookie"尝试，未走通完整登录闭环 | `xhs_login_sms.js` |
| `xhs_login_fg.js` | 扫码前台版；扫码动作与登录态保存跨会话会断，登录态不落盘 | `xhs_login_sms.js` |
| `xhs_login_qr.js` | headless 二维码截图版；300012 指纹墙 + 接收信号会话易被中断 | `xhs_login_sms.js` |
| `xhs_submit_code.js` | 精简版跨会话填码、漏勾协议，静默不发码（LESSONS 明写"仅留作参考"） | `xhs_login_sms.js` |

> 注意：`aweme_detail.json` 在 `douyin_detail.js` 里是**产物输出名**（运行时按 `outdir/aweme_detail.json` 重新生成），移走的是 12-16 的一次运行样本，脚本功能不受影响。
