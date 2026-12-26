<div align="center">
  <a href="https://github.com/Ryshcyn/ok-cube-duel">
    <img src="docs/images/logo.png" width="160" height="160" alt="OK-WW 命运博弈 Logo">
  </a>
</div>

<div align="center">

# ok-cube-duel

_✨ OK-WW「命运博弈」插件 · 方块对决自动对局托管 / 全徽记、收藏品与 42 种场地特殊效果适配 ✨_

<a href="./LICENSE">
  <img src="https://img.shields.io/badge/license-MIT-blue.svg" alt="license">
</a>
<a href="https://github.com/Ryshcyn/ok-cube-duel/releases">
  <img src="https://img.shields.io/badge/version-v1.1.0-orange.svg" alt="release">
</a>
<img src="https://img.shields.io/badge/OK--WW-v3.8.4%2B-brightgreen.svg" alt="ok-ww">
<img src="https://img.shields.io/badge/platform-Windows-blue.svg" alt="platform">
<img src="https://img.shields.io/badge/deps-zero%20extra-lightgrey.svg" alt="zero-deps">

</div>

---

## 📖 介绍

面向《鸣潮》活动 **「方块对决·命运博弈」** 的 **OK-WW** 自动对局插件（原生支持本地端与**云·鸣潮**）：选关、配队、大世界找 NPC、切难度与押注继续由你掌控；点击「开始挑战」进入战斗后自动接管整场对局直至结算。
**建议云鸣潮使用,挂一晚上都没事。简单凑一套骰子，先去打boss，再回来清剩下小怪会容易很多！！！** 

> 原生兼容 **OK-WW v3.8.4+**，直接放入 `working\ok_import\ok_cube_duel\` 即可加载，无需安装任何额外依赖。

### ✨ 核心特性

- **无感自动对局（后台监听）**：在大世界、选关与挑战详情页完全静默不抢鼠标；进入战斗后自动切换 `2.0X` 倍速、点掉开局特殊效果与教学弹窗、完成投掷/选骰/重投/结算，并在结算界面自动点击「下一步」与「确定」。
- **开局点击图标实锤确认 + 29 类 3D 骰子神经网络**：
  - 进局首回合自动点击左下角核心徽记与 1~3 槽收藏品图标，直接 OCR 右侧详情弹窗确认精确中文名与徽记等级（遇到生僻字自动触发单槽图像兜底），并在「信息」面板与日志实时展示。
  - 内置纯 `numpy` 推理的 29 类 3D 骰子神经网络 `DiceNet`（`44 KB`，单骰 `<0.3ms`，零 PyTorch/YOLO 重依赖），支持挑战详情无感缓存 6 骰池与场上每颗骰子种类 + 紫色减益光环识别，日志逐掷输出 `[场上骰子] 全部 / 选中 / 留骰` 明细。
- **全 7 徽记 + 40 骰子特效 + 47 收藏品 + 42 场地规则**：
  - **聚响徽记**：支持 L2/L3 加成，精准识别并保留「暗金方块 + 1 骰」实现 0% 空掷 100% 必出对子触发全消连击，兼顾双黑曜 50% 直出对子期望。
  - **深岩徽记**：支持单 1/单 5 滚雪球，同点数优先保留 `暗绿`/`翠蓝` 进重投池，3 骰留 `暗金+双黑曜` 冲三条全消。
  - **共舞 / 灵药 / 热焰 / 不夜 / 命运**：支持共舞 L2/L3 顺子与 ≥5 颗爆发、灵药结合 `桂冠方块` 自动推断本回合灵药点数凑 6 骰全消、热焰炽炎态检测、不夜收益标记与纯金/黄玉/钻石联动。
  - **全量场地规则**：完整适配 `倾覆·Ⅱ`（未连击前不误斩杀、强制冲全消连击）、`倾覆·Ⅳ`（无视我方徽记与收藏品时自动屏蔽按标准规则算）、`律令·Ⅲ`（最多选 4 颗）、`律令·Ⅶ`（单次伤害封顶止盈）、`律令·Ⅺ`（奇数回合减分）等全部 42 种场地词条。
- **中途接管与闭环自愈**：对局中途开关任务会自动读取左上角场地特殊效果并继续托管；选骰后闭环校验 UI 实时得分与斩杀线，防卡死、防重投连点。
- **插件内一键更新**：页面右上角「更新插件」按钮直接检查 GitHub Release、下载并交给主程序暂存，重启 OK-WW 生效，不依赖被隐藏的 Plugins 页。

---

## 🖼️ 效果示例

**插件界面：右上角一键更新 + 实时展示核心徽记、收藏品、场上骰子明细与当前决策**

![命运博弈插件界面](docs/images/ui-preview.png)

**自动对局：开局点击实锤徽记/等级与 1~3 槽收藏品，全要素视觉识别与动态止盈决策**

![自动对局界面](docs/images/battle-preview.jpg)

---

## 💿 安装

> **OK-WW v3.8.4 起「插件」页默认隐藏**
>
> v3.8.4 把 `working/config.py` 里的 `'plugin'` 设为 `False`，左侧不再创建 Plugins 页。已安装的插件仍会加载，只是没有图形入口安装/更新。
> - **v3.8.4 及更新**：按下方「手动安装」解压放入 `working\ok_import\ok_cube_duel\` 即可；安装后可直接用插件内的 **「更新插件」** 按钮在线更新。
> - **v3.8.3 及更早**（或手动恢复 Plugins 页）：可通过 Plugins 页 **Add from GitHub** / **Add from ZIP** 安装。

### 推荐方式：手动安装（OK-WW v3.8.4+，无需 Plugins 页）

1. 前往 [Releases](https://github.com/Ryshcyn/ok-cube-duel/releases) 下载 `ok-cube-duel-<版本>.zip`。
2. **完全退出** OK-WW（包括系统托盘）。
3. 将压缩包解压到 `OK-WW 安装目录\data\apps\ok-ww\working\ok_import\ok_cube_duel\`（若没有 `ok_import` 文件夹，直接新建即可）。
4. 确认解压后的目录结构为 `ok_import\ok_cube_duel\manifest.json`，且 `manifest.json` 与 `CubeDuelBattleTask.py` 在同一层。
5. 启动 OK-WW，左侧出现 **「命运博弈」** 页面即安装成功。

> [!WARNING]
> **目录名必须是 `ok_cube_duel`（下划线）**，不能是 `ok-cube-duel`（连字符）。若目录名与 `manifest.json` 里的 `file_name` 不一致，OK-WW 会静默跳过该插件。

<details>
<summary>从 GitHub / ZIP 安装（需 Plugins 页）</summary>

- **从 GitHub**：OK-WW → **Plugins** → **Add from GitHub**，填入 `https://github.com/Ryshcyn/ok-cube-duel`，选择 Release 中的 `ok-cube-duel-<版本>.zip` 安装。
- **从本地 ZIP**：下载 Release ZIP → OK-WW → **Plugins** → **Add from ZIP**。首次安装直接生效，覆盖安装按提示重启 OK-WW。

</details>

<details>
<summary>本地源码一键打包并安装</summary>

```powershell
D:\ok-ww\data\apps\ok-ww\python\python.exe scripts\build_plugin.py --install
```

脚本会自动打包 `dist/ok-cube-duel-<版本>.zip` 并覆盖安装到 `working\ok_import\ok_cube_duel`，重启 OK-WW 生效。

</details>

---

## 🔄 更新与卸载

- **插件内一键更新（推荐，v3.8.4+ 无需 Plugins 页）**：在左侧 **「命运博弈」** 页面右上角点击 **「更新插件」**——插件会自动检查 GitHub Release、下载新版压缩包并交给 OK-WW 主程序暂存，重启 OK-WW 后自动应用生效。
- **有 Plugins 页**：点 **Update to vX.Y.Z** 暂存更新，按提示重启 OK-WW 生效；重启前可点 **Cancel pending change** 取消。
- **手动覆盖更新**：到 [Releases](https://github.com/Ryshcyn/ok-cube-duel/releases) 下载新版 ZIP，完全退出 OK-WW，解压覆盖 `working\ok_import\ok_cube_duel` 后重启。
- **卸载插件**：完全退出 OK-WW，直接删除 `working\ok_import\ok_cube_duel` 文件夹即可。

> 诊断截图保存在 `working\logs\ok_cube_duel\`，更新或卸载不会影响游戏本体与其他任务配置。

---

## 🎉 使用与配置说明

在左侧 **「命运博弈」** 页面开启 **自动对局** 即可常驻待机；你照常配队、选 NPC、选关并点击 **「开始挑战」**，进局后自动托管到结束。

| 选项 | 默认值 | 说明 |
| :--- | :---: | :--- |
| **策略风格** | `均衡` | 控制重投期望系数与止盈门槛，详见下方三种风格介绍 |
| **自动2倍速** | 开启 | 检测到当前为 `1.0X` 时自动切换至 `2.0X` |
| **结算自动继续** | 开启 | 胜负结算自动点击「下一步」与「确定」 |
| **超时保存现场** | 开启 | 单状态停滞超 20 秒自动保存现场截图与状态 JSON 至 `logs/ok_cube_duel/` |

### 🎯 三种策略风格介绍

| 风格 | 重投倾向 | 剩 1 骰止盈线 | 核心特点与适用场景 |
| :--- | :---: | :---: | :--- |
| **保守** | 偏稳健（期望系数 `0.85x`） | `≥ 250` 分即止盈 | 极力避免空掷丢分，高分（`≥2200`）连击也会落袋为安。适合 **空掷扣血（焚燃·Ⅰ/衡平·Ⅷ）**、**重投减半（焚燃·Ⅲ）** 或残血稳吃低保局。 |
| **均衡** | 数学期望最优（期望系数 `1.00x`） | `≥ 350` 分止盈 | 严格按实时空掷概率与下掷数学期望做动态止盈，兼顾连击爆发与稳定性。适合偏稳健的日常挂机。 |
| **激进（推荐）** | 偏搏连击（期望系数 `1.18x`） | `≥ 500` 分止盈 | **实测推荐**，更积极保留暗金/双黑曜/高倍率组合冲 6 骰全消连击与单回合超高爆发，非常适合 **聚响/深岩/共舞速杀**、**倾覆·Ⅱ（需连击斩杀）** 以及大多数高难关卡。 |

> 提示：云·鸣潮玩家强烈建议搭配另一款插件 [**ok-cloud-pointer-lock（云鸣潮视角锁）**](https://github.com/Ryshcyn/ok-cloud-pointer-lock)，大世界 360° 手操找 NPC 与后台挂机一键实时切换，无需重启。
> **推荐以云鸣潮方式运行，实测0封号**。

---

## 🧠 识别与算法说明

| 模块 | 实现方式 |
| :--- | :--- |
| **规则数据** | 内置 `data/fatedice_rules.json`（40 方块、7 玩家核心徽记全等级、47 收藏品结构化效果、49 计分项、42 场地特殊效果） |
| **图标与神经网络** | 内置 `data/icon_bank.npz`（`310 KB`）+ 训练好的 29 类 3D 骰子神经网络 `data/dice_net.npz`（`44 KB`，96→128→64→29 纯 `numpy` 推理 `<0.3ms`，无 PyTorch/YOLO 重依赖） |
| **战斗识别** | 开局点击左下角图标实锤确认徽记/等级与 1~3 槽收藏品 + 2D 菱形点数模板（1~6 + 选中态）+ 挑战详情 6 骰池缓存 + DiceNet 3D 骰子身份与紫色减益光环识别 |
| **决策引擎** | 斩杀优先（遵循 `倾覆·Ⅱ` 连击前置）+ 6 骰全消连击 + 徽记/暗金/黑曜/桂冠专属期望 DP + 选骰后刷新帧闭环校验与自动纠偏 |

---

## ⚠️ 安全提醒

- 请保持游戏客户端为 **简体中文、16:9 分辨率**（以 1920×1080 基准自适应缩放）。
- 本插件仅通过截图识别与模拟点击完成界面操作，不读取游戏内存、不修改游戏文件。
- 使用第三方自动化辅助工具存在一定账号风险，请自行评估并承担使用后果。

---

## 📄 许可证

本插件基于 [OK-WW](https://ok-script.com/ok-ww) 与 [ok-script](https://ok-script.com) 开发，采用 **MIT** 开源许可证，详见 [LICENSE](LICENSE)。
