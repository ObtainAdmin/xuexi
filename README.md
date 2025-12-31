# 课程自动播放系统 - 初始化配置指南

## 概述

本程序是基于 PyQt5 + OpenCV + PyAutoGUI 开发的课程自动播放工具，核心功能包括：
- 手动提取课程数据，支持跨域 iframe 加载
- 图像识别定位 bigplay.png 播放按钮并模拟点击
- 自动倒计时播放、弹窗检测处理
- 适配无 Tesseract-OCR 环境（仅禁用 OCR，保留模板匹配核心功能）
- 报错自动停止播放，提供详细错误提示

**程序版本：** v4.4（手动提取 + 容错版）
**核心依赖版本参考：**
- PyQt5 >= 5.15.0
- OpenCV-Python >= 4.5.0
- PyAutoGUI >= 0.9.54
- Pytesseract >= 0.3.10

## 一、环境准备

### 1. 操作系统
- 支持 Windows 7/10/11（推荐 64 位系统）
- 暂不支持 macOS/Linux（核心依赖 PyAutoGUI/OpenCV 可兼容，但路径配置需适配）

### 2. Python 版本
- 推荐 Python 3.7 ~ 3.10（过高版本可能导致 PyQt5 兼容性问题）

## 二、依赖安装

### 1. 核心依赖安装
打开命令提示符（CMD）/ 终端，执行以下命令安装所有依赖：

```bash
pip install pyqt5 pyqtwebengine opencv-python pyautogui pillow numpy pytesseract
```

### 2. 可选：Tesseract-OCR 安装（非必须）
程序已做容错处理，无 Tesseract 仅禁用 OCR 文字识别，保留模板匹配功能。如需启用 OCR：

**步骤 1：下载安装包**
- 官网下载地址：https://github.com/UB-Mannheim/tesseract/wiki
- 推荐下载 `tesseract-ocr-w64-setup-v5.3.0.20221214.exe` 及以上版本

**步骤 2：安装配置**
- 安装时勾选「中文（简体）语言包」（Chinese (Simplified)）
- 记住安装路径（默认：`C:\Program Files\Tesseract-OCR`）
- 配置系统环境变量：
    - 新建变量 `TESSDATA_PREFIX`，值为 `C:\Program Files\Tesseract-OCR\tessdata`
    - 将 `C:\Program Files\Tesseract-OCR` 添加到系统 Path 变量

**步骤 3：验证安装**
- CMD 执行 `tesseract -v`，输出版本信息即安装成功

## 三、程序配置

### 1. 路径配置（可选）
打开程序源码 `1.py`，修改以下配置项（根据实际环境调整）：

```python
# Tesseract-OCR 路径（仅安装后需修改）
pytesseract.pytesseract.tesseract_cmd = r'C:\Program Files\Tesseract-OCR\tesseract.exe'

# bigplay.png 模板路径（必须配置）
BIGPLAY_TEMPLATE_PATH = r"bigplay.png"

# 模板匹配阈值（0-1，默认0.8）
MATCH_THRESHOLD = 0.8
```

### 2. bigplay.png 模板准备（必须）

**步骤 1：截取播放按钮**
- 打开课程播放页面，找到「播放」按钮（bigplay 按钮）
- 使用截图工具（如微信截图、Snipaste）精准截取按钮区域，保存为 `bigplay.png`
- 建议截图尺寸与实际按钮一致，避免缩放导致匹配失败

**步骤 2：放置模板文件**
- 将 `bigplay.png` 放到程序源码同目录，或修改 `BIGPLAY_TEMPLATE_PATH` 指向实际路径（如 `r"D:\project\bigplay.png"`）

### 3. 目标网址配置（可选）
- 程序默认加载地址：`https://www.kj.huayuzj.com/studyCenter`
- 可直接在程序地址栏修改为目标课程网址

## 四、运行程序

### 1. 启动方式
CMD 进入程序目录，执行：

```bash
python 1.py
```

### 2. 核心操作流程

| 步骤 | 操作 | 说明 |
|------|------|------|
| 1 | 加载主页面 | 等待页面加载完成（状态栏提示「主页面加载完成」） |
| 2 | 提取 iframe | 点击「🔑 一键提取 iframe 并加载」，解决跨域问题 |
| 3 | 提取课程数据 | 点击「📊 提取课程数据（手动）」，获取课程列表 |
| 4 | 初始化播放列表 | 点击「▶️ 初始化未完成课程播放列表」，筛选未完成课程 |
| 5 | 开始播放 | 点击「🎬 开始自动播放未完成课程」，程序自动执行：<br>1. 图像识别定位课程 → 点击<br>2. 识别 bigplay.png → 点击<br>3. 自动倒计时 + 弹窗检测 |
| 6 | 停止播放 | 点击「⏹️ 停止自动播放」，立即终止流程 |

## 五、常见问题解决

### 问题 1：AttributeError: 'CourseAutoPlayer' object has no attribute 'playback_log'
**原因：** 组件初始化顺序错误
**解决：** 确保 `playback_log` 组件在 `check_tesseract_availability` 方法前初始化（源码已修复）

### 问题 2：Error opening data file ... chi_sim.traineddata
**原因：** 缺少中文语言包或环境变量未配置
**解决：**
1. 下载中文语言包：https://github.com/tesseract-ocr/tessdata/raw/main/chi_sim.traineddata
2. 放到 `C:\Program Files\Tesseract-OCR\tessdata` 目录
3. 重启程序 / 电脑

### 问题 3：bigplay.png 匹配失败
**原因：** 模板截图不精准、阈值过高、播放区域坐标错误
**解决：**
- 重新截取精准的 bigplay 按钮截图
- 降低 `MATCH_THRESHOLD`（如改为 0.7）
- 检查播放区域坐标是否正确（日志会输出截图区域）

### 问题 4：程序点击位置偏移
**原因：** 屏幕分辨率 / 缩放比例导致坐标计算错误
**解决：**
- 将屏幕缩放比例设为 100%（Windows 设置→系统→显示→缩放）
- 确保浏览器窗口在屏幕可视区域，未被遮挡

### 问题 5：页面加载后无法提取课程数据
**原因：** 页面 DOM 结构变化、iframe 未加载完成
**解决：**
- 点击 F12 开发者工具，检查课程列表元素是否为 `.list1 .item`
- 手动提取 iframe 地址并加载（开发者工具→元素检查→提取 iframe 地址）

## 六、注意事项

- 运行程序时，确保课程页面在前台，未被最小化 / 遮挡
- 自动播放过程中，请勿移动鼠标 / 操作键盘，避免干扰模拟点击
- 如遇弹窗检测失效，可手动点击弹窗继续，程序会自动恢复倒计时
- 建议先测试单条课程播放，确认流程正常后再批量播放

## 七、项目结构