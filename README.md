<p align="center"><img src="docs/gallery/cover.webp" alt="晴空之室的插画封面：两朵小云和一瓶铃兰坐在浅紫色圆窗边" width="960"></p>

<h1 align="center">晴空之室 · Sunroom</h1>

<p align="center">给 Windows 版 Codex 添一扇窗。</p>

<p align="center"><a href="#窗边预览">看预览</a>　·　<a href="#安装与恢复">安装与恢复</a>　·　<a href="docs/guide.md">使用手册</a></p>

## 窗边预览

![白昼预览，浅色窗景下显示合成的聊天正文、代码和输入框](docs/gallery/day.webp)

<details>
<summary>天黑以后 · 深色预览</summary>

![星夜预览，深色窗景下的同一段合成聊天](docs/gallery/night.webp)

</details>

两张图用默认窗景渲染，聊天内容为合成示例。[换图方法](docs/guide.md#安装与启动)

## 窗边可以做什么

- **换个窗景**　默认附晴空之室的窗景和小龙娘。让房间跟随本机时间，也可以固定晨曦、白昼、暮色或星夜。背景可以调浓淡，也可以只留底色。[美术署名和许可](art-license.txt)
- **把字调舒服**　「字体」页内置云朵圆体、铃兰手札和龙角布丁，也可选本机字体。云朵圆体配合开放补字覆盖 GB 2312 全部 6763 个汉字。图标可以切回原生样式。[字体来源与许可](sunroom-fonts-notice.txt)
- **偶尔留一句悄悄话**　这是默认关闭的实验功能。完成本地接入后，可以选择在哪些阶段允许悄悄话，并给单个聊天静音。[悄悄话与隐私](docs/guide.md#权限隐私和悄悄话)

## 安装与恢复

需要 Windows、微软商店版 Codex 和 Python 3.11 或更新版本（含 `pythonw.exe`）。安装前请保存工作，再从系统托盘完全退出 Codex。在仓库目录运行以下命令。

```powershell
python -B manage.py check
python -B manage.py install
```

安装完成后，从桌面「晴空之室 · 本地候选」启动。**想回到官方界面时，从托盘完全退出，再用原来的 Codex 图标打开。** [升级、撤下快捷方式和回退](docs/guide.md#升级退出和恢复)

已在 Windows 11 与微软商店 Codex 26.1201.5006.0 上校验。晴空之室是独立第三方项目，当前版本供本地试用。[素材来源与第三方致谢](third-party.md)
