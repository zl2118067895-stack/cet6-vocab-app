# CET-6 易混词记忆（手机 / 电脑跨端 Web PWA + Windows 极简桌面版）

一款面向英语六级（CET-6）的极简风格背单词工具，聚焦 **“易混词（形近 + 音近）双维度区分记忆”**，采用 **Local-First（本地优先 + 云端同步）** 架构，同时提供 **手机/电脑浏览器免安装 PWA 网页版** 与 **Windows 独立单文件 `.exe` 桌面版**。

> **手机 / 电脑在线直达（支持离线添加到主屏幕）**：  
> **[https://zl2118067895-stack.github.io/cet6-vocab-app/](https://zl2118067895-stack.github.io/cet6-vocab-app/)**

---

## 手机与电脑双端使用指南

### 1. 手机端（iPhone / Android 免安装 PWA）
直接使用手机浏览器打开 [在线网页版](https://zl2118067895-stack.github.io/cet6-vocab-app/)，首次加载完 6,703 词全词库后即可通过 Service Worker **完全离线背词**：
- **iPhone (Safari)**：点击底部 **分享按钮** → 选择 **「添加到主屏幕」**，即可像原生 App 一样全屏打开。
- **Android (Chrome / Edge)**：点击右上角菜单 → 选择 **「添加到主屏幕」** 或 **「安装应用」**。

### 2. 电脑端（网页版 & Windows 桌面 `.exe` 双选择）
- **任意电脑浏览器（Windows / macOS / Linux）**：直接访问在线链接，支持与桌面版一致的全键盘快捷键（`Space` / `1` / `2` / `3` / `R` / `P` / `C` / `←` / `Ctrl+F`）。
- **Windows 独立桌面软件（`.exe`）**：运行根目录 `build.bat` 打包为无黑框单文件 `CET6Vocab.exe`，离线调用 Windows SAPI5 美式英语引擎，自动创建桌面快捷方式。

### 3. 手机 ↔ 电脑跨端进度同步
网页版与 Windows `.exe` 共用完全一致的 **Supabase `user_progress` 数据表结构** 与 `updated_at` 冲突合并算法：
- **自动云同步**：在电脑端和手机端的「设置」页填入相同的 `SUPABASE_URL`、`SUPABASE_KEY` 与 `user_id`，即可自动双向同步学习进度。
- **零配置本地迁移**：也可随时在网页版「同步」页点击 **导出 JSON 进度备份 / 导入恢复进度**，无需任何服务器。

---

## 核心功能亮点

1. **易混词双维度辨析（形近 + 音近 + 形音俱近）**
   - 每个易混词组标注类型：`形近`（如 `adapt / adopt / adept`）、`音近`（如 `principal / principle`、`stationary / stationery`、`desert / dessert`）与 `形音俱近`（如 `complement / compliment`）。
   - **拼写 & 美式 IPA 音标双重 Diff 高亮**：拼写差异以柔和暖色标出，IPA 音素与重音位置（`ˈ` / `ˌ`）差异以柔和蓝色标出；无论是并排对比卡片还是忘记后的「易混淆点辨析」中都会高亮区分。
   - **默认收起对比面板，按需展开**：翻卡、按 `Space`、或点「忘记 / 模糊」进入详情页时，易混词并排对比面板默认收起；点击展开（`C`）或触发对比连读（`P`）时再展开。
   - **美式英语自动发音 + 加重对比连读**：翻卡自动美式发音；按 `P` 以慢速清晰重读方式依次对比朗读同组易混词，同步高亮当前朗读卡片。
   - **词根词缀拆解**：点「忘记 / 模糊」进入详情页时展示词根词缀拆解，并重点标注前缀/后缀**通常表示什么**以及**在本词中作什么意思**。
   - **双模式专项测验**：支持 **语境填空**（六级真题风格例句挖空）与 **听音辨词**（隐藏拼写听美式发音选词）。
2. **SM-2 间隔重复 + 全键盘操作 + `← 上一词` 完整撤回**
   - 每组学习词数严格等于设定值（例如每组 10 词），支持随时点 `← 上一词` 回退并精确撤回上一次打分状态。
   - `Space`：展开释义 / 详情页切下一词
   - `1` / `2` / `3`：忘记 / 模糊 / 认识
   - `←`：上一词（支持回退改判）
   - `R`：重听当前单词美式发音
   - `P`：美式慢速加重对比连读同组易混词
   - `C`：展开/收起易混词并排对比面板
   - `Ctrl+F`：一键跳转「六级查词」
3. **内置完整六级大纲全词库（6,703 词）与即时查词**
   - 内置完整 CET-6 大纲全词库（含四级基础 + 六级全部大纲词共 6,703 词、90.5% 美式 IPA 音标与 1,634 组双维度易混聚类），支持英文前缀/模糊搜索与中文释义反查，并可一键加入今日复习。

---

## 项目目录结构

```text
cet6-vocab-app/
├── docs/                           # 手机 / 电脑跨端 PWA（GitHub Pages 部署目录）
│   ├── index.html                  # 响应式单页应用入口（桌面侧栏 / 手机底栏）
│   ├── styles.css                  # 极简浅色/深色主题与移动端适配样式
│   ├── manifest.json               # PWA 应用清单（支持添加到手机主屏幕）
│   ├── sw.js                       # Service Worker（离线缓存词库与静态资源）
│   ├── js/                         # 前端纯原生 ES 模块（零构建依赖）
│   │   ├── app.js                  # 主界面交互、学习队列、撤回、查词、测验
│   │   ├── store.js                # localStorage 进度存储 + Supabase REST 同步
│   │   ├── diff.js                 # 拼写 + IPA 音素/重音双重 Diff 高亮算法
│   │   ├── morphology.js           # 词根词缀拆解（精编词库 + 规则引擎）
│   │   ├── sm2.js                  # 标准 SM-2 间隔重复算法
│   │   └── tts.js                  # Web Speech API 美式发音与慢速对比连读
│   └── data/                       # 导出的 6,703 词全词库与精编词根词缀数据
├── main.py                         # Windows 桌面版入口（PySide6）
├── requirements.txt                # Python 依赖
├── .env.example                    # 云端同步环境变量模板
├── build.bat                       # PyInstaller 单文件 .exe 打包脚本
├── core/                           # 桌面版核心模块（SM-2 / Diff / 语音聚类 / 词根拆解 / SAPI5 TTS）
├── data/                           # 桌面版 SQLite 存储、云端同步与词库 JSON
├── ui/                             # 桌面版 PySide6 极简 UI 视图与组件
├── scripts/                        # 六级全词库构建、图标生成、Web PWA 数据导出脚本
└── tests/                          # 单元测试套件（28 项测试）
```

---

## Windows 桌面版快速启动与打包

```powershell
# 1. 创建并激活虚拟环境（Python 3.11+）
python -m venv .venv
.\.venv\Scripts\Activate.ps1

# 2. 安装依赖
pip install -r requirements.txt

# 3. 运行单元测试
pytest -v

# 4. 启动桌面软件
python main.py

# 5. 打包为独立无黑框单文件 .exe 并自动创建桌面快捷方式
.\build.bat
```

如更新了 `data/cet6_full.json` 或 `core/morphology.py`，可运行以下命令同步更新 `docs/` 下的 PWA 静态数据：

```powershell
python scripts/export_web_data.py
```

---

## 导入自定义六级词库

软件已内置 6,703 词完整六级大纲词库及 65 组高频精编易混词。如需基于自定义词表重新聚类（支持 JSON / JSONL / CSV）：

```powershell
python scripts/build_cet6_dataset.py --input path\to\cet6_raw.json --output cet6_data.json --version 2.1.0
```

---

## 配置 Supabase 跨端云同步（手机 + 电脑共用）

### 1. 在 Supabase SQL Editor 中创建数据表

```sql
-- 1) 用户学习进度表（手机 PWA 与 Windows 桌面版共用，按 updated_at 双向合并）
create table if not exists public.user_progress (
    user_id text not null,
    word_id text not null,
    easiness_factor double precision not null default 2.5,
    interval integer not null default 0,
    repetitions integer not null default 0,
    next_review_at timestamptz not null,
    wrong_count integer not null default 0,
    updated_at timestamptz not null default now(),
    primary key (user_id, word_id)
);

-- 2) 静态词库发布版本表（可选）
create table if not exists public.vocab_releases (
    id bigserial primary key,
    version text not null unique,
    download_url text not null,
    created_at timestamptz not null default now()
);

-- 个人私有项目使用 anon key 同步时可按需配置 RLS 策略：
-- alter table public.user_progress enable row level security;
-- create policy "allow_anon_progress" on public.user_progress for all using (true) with check (true);
```

### 2. 配置密钥

- **Windows 桌面版**：将 `.env.example` 复制为 `.env` 或在「设置」页填写：
  ```env
  SUPABASE_URL=https://your-project-id.supabase.co
  SUPABASE_KEY=your-supabase-anon-key
  CET6_USER_ID=my_cet6_account
  CET6_SYNC_MODE=auto
  ```
- **手机 / 电脑 PWA 网页版**：打开「设置」页填写相同的 `Supabase URL`、`Anon Key` 与 `用户 ID` 并保存，再在「同步」页点击「立即双向同步」即可。
