import sys
import json
import html
import re
import time
import cv2
import pyautogui
import numpy as np
from PIL import ImageGrab, Image
import pytesseract
from PyQt5.QtWidgets import (
    QApplication, QMainWindow, QToolBar, QLineEdit, QAction,
    QWidget, QVBoxLayout, QTextEdit, QDialog, QPushButton, QLabel,
    QTableWidget, QTableWidgetItem, QGridLayout, QMessageBox, QTabWidget,
    QHBoxLayout, QProgressBar, QGroupBox
)
from PyQt5.QtWebEngineWidgets import QWebEngineView, QWebEnginePage, QWebEngineSettings
from PyQt5.QtCore import (
    QUrl, Qt, QTimer, QDateTime, QEventLoop, QThread, pyqtSignal, QTime, QPoint, QRect
)
from PyQt5.QtGui import QKeySequence, QFont, QPixmap

# ------------------------ 基础配置 ------------------------ #
# Tesseract-OCR路径（可选，无则自动跳过OCR）
pytesseract.pytesseract.tesseract_cmd = r'C:\Program Files\Tesseract-OCR\tesseract.exe'
# bigplay.png模板路径（需用户准备该图片）
BIGPLAY_TEMPLATE_PATH = r"bigplay.png"
# 模板匹配阈值
MATCH_THRESHOLD = 0.8

# ------------------------ 播放控制线程（不变） ------------------------ #
class PlaybackThread(QThread):
    update_progress = pyqtSignal(int, str)
    update_status = pyqtSignal(str)
    playback_finished = pyqtSignal()

    def __init__(self, web_view, total_seconds):
        super().__init__()
        self.web_view = web_view
        self.total_seconds = total_seconds
        self.remaining_seconds = total_seconds
        self.is_paused = False
        self.is_stopped = False

    def run(self):
        self.update_status.emit(f"开始播放，总时长：{self.format_time(self.total_seconds)}")
        while self.remaining_seconds > 0 and not self.is_stopped:
            if not self.is_paused:
                self.remaining_seconds -= 1
                progress = int((1 - self.remaining_seconds/self.total_seconds) * 100)
                self.update_progress.emit(progress, self.format_time(self.remaining_seconds))
                self.update_status.emit(f"剩余播放时间：{self.format_time(self.remaining_seconds)}")
            time.sleep(1)
        if not self.is_stopped:
            self.update_status.emit("播放完成！开始标记课程为已完成")
            self.playback_finished.emit()

    def pause(self):
        self.is_paused = True
        self.update_status.emit("播放暂停")

    def resume(self):
        self.is_paused = False
        self.update_status.emit("播放恢复")

    def stop(self):
        self.is_stopped = True
        self.update_status.emit("播放终止")

    @staticmethod
    def format_time(seconds):
        hours = seconds // 3600
        minutes = (seconds % 3600) // 60
        secs = seconds % 60
        if hours > 0:
            return f"{hours:02d}:{minutes:02d}:{secs:02d}"
        return f"{minutes:02d}:{secs:02d}"

# ------------------------ 开发者工具（不变） ------------------------ #
class DeveloperToolsDialog(QDialog):
    def __init__(self, web_view, parent=None):
        super().__init__(parent)
        self.web_view = web_view
        self.setWindowTitle("开发者工具 - F12")
        self.setGeometry(100, 100, 1200, 800)

        self.code_font = QFont()
        self.code_font.setFamily("Consolas, Monaco, 等线")
        self.code_font.setPointSize(10)

        self.tab_widget = QTabWidget()

        self.console_widget = QTextEdit()
        self.console_widget.setReadOnly(True)
        self.console_widget.setPlaceholderText("JavaScript控制台输出将显示在这里...")
        self.console_widget.setFont(self.code_font)
        self.tab_widget.addTab(self.console_widget, "控制台")

        self.inspector_container = QWidget()
        self.inspector_layout = QVBoxLayout(self.inspector_container)

        self.inspector_toolbar = QHBoxLayout()
        self.refresh_inspector_btn = QPushButton("刷新DOM结构")
        self.refresh_inspector_btn.clicked.connect(self.refresh_dom_inspector)
        self.inspector_toolbar.addWidget(self.refresh_inspector_btn)

        self.extract_iframe_btn = QPushButton("提取iframe地址并加载")
        self.extract_iframe_btn.clicked.connect(self.extract_and_load_iframe_url)
        self.inspector_toolbar.addWidget(self.extract_iframe_btn)

        self.inspector_toolbar.addStretch()

        self.inspector_widget = QTextEdit()
        self.inspector_widget.setReadOnly(True)
        self.inspector_widget.setPlaceholderText("点击「刷新DOM结构」加载页面元素...")
        self.inspector_widget.setFont(self.code_font)
        self.inspector_widget.setLineWrapMode(QTextEdit.NoWrap)

        self.inspector_layout.addLayout(self.inspector_toolbar)
        self.inspector_layout.addWidget(self.inspector_widget)
        self.tab_widget.addTab(self.inspector_container, "元素检查")

        self.network_widget = QTextEdit()
        self.network_widget.setPlaceholderText("网络请求监控")
        self.network_widget.setFont(self.code_font)
        self.tab_widget.addTab(self.network_widget, "网络")

        layout = QVBoxLayout()
        layout.addWidget(self.tab_widget)
        self.setLayout(layout)

        self.web_view.page().javaScriptConsoleMessage = self.on_js_console_message
        self.refresh_dom_inspector()

    def on_js_console_message(self, level, message, line_number, source_id):
        level_text = {0: "INFO", 1: "WARNING", 2: "ERROR"}.get(level, "UNKNOWN")
        timestamp = QDateTime.currentDateTime().toString("yyyy-MM-dd hh:mm:ss")
        log_entry = f"[{timestamp}] [{level_text}] {message} (Line: {line_number})\n"
        self.console_widget.append(log_entry)
        cursor = self.console_widget.textCursor()
        cursor.movePosition(cursor.End)
        self.console_widget.setTextCursor(cursor)

    def refresh_dom_inspector(self):
        self.inspector_widget.setPlaceholderText("正在加载DOM结构...")
        dom_js = """
            (function() {
                function formatHTML(html) {
                    var indent = 0, formatted = '', lines = html.split(/\\r?\\n/), indentChar = '  ';
                    for (var i = 0; i < lines.length; i++) {
                        var line = lines[i].trim();
                        if (!line) continue;
                        if (line.startsWith('</')) indent = Math.max(0, indent - 1);
                        formatted += indentChar.repeat(indent);
                        if (line.startsWith('<') && !line.startsWith('</') && !line.endsWith('/>') && !line.match(/<(meta|link|br|hr|img)/)) indent++;
                        formatted += line + '\\n';
                    }
                    return formatted;
                }
                var doctype = new XMLSerializer().serializeToString(document.doctype);
                var html = document.documentElement.outerHTML;
                return formatHTML(doctype + '\\n' + html);
            })();
        """
        def handle_dom_result(result):
            if result:
                self.inspector_widget.setText(html.escape(result))
            else:
                self.inspector_widget.setPlaceholderText("获取DOM失败！")
        self.web_view.page().runJavaScript(dom_js, handle_dom_result)

    def extract_and_load_iframe_url(self):
        extract_js = """
            var myCourseIframe = document.getElementById('myCourse');
            if (myCourseIframe) {
                console.log("提取到iframe地址：", myCourseIframe.src);
                return myCourseIframe.src;
            } else {
                return '';
            }
        """
        def handle_extract(result):
            if result and result.strip():
                self.parent().load_url_directly(result.strip())
                QMessageBox.information(self, "成功", f"已提取并加载iframe地址：\n{result.strip()}")
                self.close()
            else:
                QMessageBox.warning(self, "失败", "未找到myCourse iframe的地址！")
        self.web_view.page().runJavaScript(extract_js, handle_extract)

# ------------------------ 主窗口（核心修改） ------------------------ #
class CourseAutoPlayer(QMainWindow):
    def __init__(self):
        super().__init__()
        # 核心状态标记（移除poll_count/poll_timer）
        self.is_page_loaded = False
        self.is_data_extracted = False
        self.course_data = []
        self.unfinished_courses = []
        self.current_playing_course = None
        self.playback_thread = None
        self.popup_check_timer = QTimer()
        self.dev_tools = None
        self.tesseract_available = False  # OCR可用性标记

        # 窗口设置
        self.setWindowTitle("课程自动播放系统（手动提取+容错版）")
        self.setGeometry(100, 100, 1400, 900)

        # 核心浏览器组件
        self.web_view = QWebEngineView()
        settings = self.web_view.settings()
        settings.setAttribute(QWebEngineSettings.JavascriptEnabled, True)
        settings.setAttribute(QWebEngineSettings.LocalStorageEnabled, True)
        settings.setAttribute(QWebEngineSettings.PluginsEnabled, True)
        settings.setAttribute(QWebEngineSettings.AllowRunningInsecureContent, True)
        settings.setAttribute(QWebEngineSettings.WebAttribute.LocalContentCanAccessRemoteUrls, True)

        # 目标地址
        self.main_url = "https://www.kj.huayuzj.com/studyCenter"
        self.web_view.setUrl(QUrl(self.main_url))
        self.web_view.loadFinished.connect(self.on_main_page_loaded)

        # 工具栏
        self.toolbar = QToolBar("操作栏")
        self.addToolBar(self.toolbar)

        # 核心功能按钮
        self.load_iframe_btn = QAction("🔑 一键提取iframe并加载（解决跨域）", self)
        self.load_iframe_btn.triggered.connect(self.auto_extract_iframe)
        self.toolbar.addAction(self.load_iframe_btn)

        self.extract_btn = QAction("📊 提取课程数据（手动）", self)
        self.extract_btn.triggered.connect(self.extract_course_data)
        self.extract_btn.setEnabled(False)
        self.toolbar.addAction(self.extract_btn)

        self.stat_btn = QAction("📈 统计课程数据", self)
        self.stat_btn.triggered.connect(self.show_statistics)
        self.stat_btn.setEnabled(False)
        self.toolbar.addAction(self.stat_btn)

        self.init_playback_btn = QAction("▶️ 初始化未完成课程播放列表", self)
        self.init_playback_btn.triggered.connect(self.init_unfinished_courses)
        self.init_playback_btn.setEnabled(False)
        self.toolbar.addAction(self.init_playback_btn)

        self.start_playback_btn = QAction("🎬 开始自动播放未完成课程", self)
        self.start_playback_btn.triggered.connect(self.start_auto_playback)
        self.start_playback_btn.setEnabled(False)
        self.toolbar.addAction(self.start_playback_btn)

        self.stop_playback_btn = QAction("⏹️ 停止自动播放", self)
        self.stop_playback_btn.triggered.connect(self.stop_auto_playback)
        self.stop_playback_btn.setEnabled(False)
        self.toolbar.addAction(self.stop_playback_btn)

        # F12开发者工具
        self.dev_tools_btn = QAction("F12 开发者工具", self)
        self.dev_tools_btn.setShortcut(QKeySequence("F12"))
        self.dev_tools_btn.triggered.connect(self.toggle_dev_tools)
        self.toolbar.addAction(self.dev_tools_btn)

        # 状态提示
        self.status_label = QLabel("状态：等待页面加载...")
        self.toolbar.addWidget(self.status_label)

        # 地址栏
        self.address_bar = QLineEdit()
        self.address_bar.setPlaceholderText("输入网址并回车（支持直接粘贴iframe地址）")
        self.address_bar.setText(self.main_url)
        self.address_bar.returnPressed.connect(self.load_url)
        self.toolbar.addWidget(self.address_bar)

        # ------------------------ 先初始化playback_log相关组件 ------------------------ #
        # 播放控制面板（必须在check_tesseract_availability前初始化）
        self.playback_panel = QGroupBox("播放控制面板")
        self.playback_layout = QVBoxLayout(self.playback_panel)

        self.playback_progress = QProgressBar()
        self.playback_progress.setRange(0, 100)
        self.playback_progress.setValue(0)
        self.playback_layout.addWidget(self.playback_progress)

        self.remaining_time_label = QLabel("剩余播放时间：--:--")
        self.remaining_time_label.setAlignment(Qt.AlignCenter)
        self.playback_layout.addWidget(self.remaining_time_label)

        self.playback_log = QTextEdit()  # 关键：先初始化playback_log
        self.playback_log.setReadOnly(True)
        self.playback_log.setMaximumHeight(150)
        self.playback_layout.addWidget(self.playback_log)

        # 主布局
        central_widget = QWidget()
        layout = QVBoxLayout(central_widget)
        layout.addWidget(self.web_view)
        layout.addWidget(self.playback_panel)
        self.setCentralWidget(central_widget)

        # ------------------------ 现在再检测Tesseract（playback_log已存在） ------------------------ #
        self.check_tesseract_availability()

        # 绑定弹窗检测槽函数
        self.popup_check_timer.timeout.connect(self.check_and_handle_popup)

        # 图像识别参数
        self.screenshot_region = None  # 课程列表截图区域
        self.playback_region = None    # 播放页面截图区域

    def log_playback(self, msg):
        """记录播放日志（增强容错）"""
        try:
            timestamp = QDateTime.currentDateTime().toString("hh:mm:ss")
            log_msg = f"[{timestamp}] {msg}"
            # 优先写入playback_log，失败则打印到控制台
            if hasattr(self, 'playback_log') and self.playback_log:
                self.playback_log.append(log_msg)
                cursor = self.playback_log.textCursor()
                cursor.movePosition(cursor.End)
                self.playback_log.setTextCursor(cursor)
            # 同时打印到控制台
            print(log_msg)
        except Exception as e:
            # 终极容错：仅打印到控制台
            print(f"日志记录失败：{str(e)}，原始消息：{msg}")

    def check_tesseract_availability(self):
        """检查Tesseract-OCR是否可用（增加语言包检测）"""
        self.tesseract_available = False
        try:
            # 1. 检测Tesseract是否安装
            pytesseract.get_tesseract_version()

            # 2. 检测中文语言包是否可用
            try:
                # 尝试识别中文（测试语言包）
                test_img = Image.new('RGB', (100, 100), (255, 255, 255))
                pytesseract.image_to_string(test_img, lang='chi_sim')
                self.tesseract_available = True
                self.log_playback("Tesseract-OCR检测可用（含中文语言包），将启用OCR文字识别")
            except Exception as lang_err:
                # 语言包缺失，禁用OCR但不崩溃
                self.log_playback(f"Tesseract-OCR已安装但缺少中文语言包：{str(lang_err)}")
                # 弹出详细提示
                QTimer.singleShot(100, lambda: QMessageBox.warning(self, "Tesseract语言包缺失",
                                                                   "⚠️ Tesseract-OCR已安装，但缺少中文语言包（chi_sim.traineddata）！\n\n"
                                                                   "解决步骤：\n"
                                                                   "1. 下载中文语言包：https://github.com/tesseract-ocr/tessdata/raw/main/chi_sim.traineddata\n"
                                                                   "2. 放到Tesseract安装目录的tessdata文件夹（如：C:\\Program Files\\Tesseract-OCR\\tessdata）\n"
                                                                   "3. 配置环境变量TESSDATA_PREFIX=Tesseract安装目录\\tessdata\n"
                                                                   "4. 重启程序\n\n"
                                                                   "当前将仅使用模板匹配功能，OCR文字识别不可用。"))
        except Exception as e:
            # Tesseract未安装
            self.log_playback(f"Tesseract-OCR未安装或路径错误：{str(e)}")
            QTimer.singleShot(100, lambda: QMessageBox.information(self, "Tesseract未检测到",
                                                                   "❌ 未检测到Tesseract-OCR或路径配置错误！\n\n"
                                                                   "解决步骤：\n"
                                                                   "1. 下载安装Tesseract：https://github.com/UB-Mannheim/tesseract/wiki\n"
                                                                   "2. 安装时勾选“中文语言包”或手动下载chi_sim.traineddata\n"
                                                                   "3. 配置环境变量TESSDATA_PREFIX=Tesseract安装目录\\tessdata\n"
                                                                   "4. 修改代码中pytesseract.pytesseract.tesseract_cmd指向正确路径\n\n"
                                                                   "当前将仅使用模板匹配功能，OCR文字识别不可用。"))
    def log_playback(self, msg):
        """记录播放日志"""
        timestamp = QDateTime.currentDateTime().toString("hh:mm:ss")
        self.playback_log.append(f"[{timestamp}] {msg}")
        cursor = self.playback_log.textCursor()
        cursor.movePosition(cursor.End)
        self.playback_log.setTextCursor(cursor)

    def toggle_dev_tools(self):
        """切换开发者工具"""
        if self.dev_tools is None or not self.dev_tools.isVisible():
            self.dev_tools = DeveloperToolsDialog(self.web_view, self)
            self.dev_tools.show()
            self.dev_tools.raise_()
            self.status_label.setText("状态：开发者工具已打开")
        else:
            self.dev_tools.hide()
            self.status_label.setText("状态：开发者工具已关闭")

    def load_url(self):
        """加载地址栏网址"""
        url_text = self.address_bar.text().strip()
        if not url_text.startswith(("http://", "https://")):
            url_text = f"https://{url_text}"
        self.reset_status()
        self.web_view.setUrl(QUrl(url_text))

    def load_url_directly(self, url):
        """直接加载指定URL"""
        self.reset_status()
        self.address_bar.setText(url)
        self.web_view.setUrl(QUrl(url))

    def reset_status(self):
        """重置状态"""
        self.is_page_loaded = False
        self.is_data_extracted = False
        self.course_data = []
        self.unfinished_courses = []
        self.current_playing_course = None
        self.extract_btn.setEnabled(False)
        self.stat_btn.setEnabled(False)
        self.init_playback_btn.setEnabled(False)
        self.start_playback_btn.setEnabled(False)
        self.stop_playback_btn.setEnabled(False)
        self.status_label.setText("状态：等待页面加载...")
        self.playback_progress.setValue(0)
        self.remaining_time_label.setText("剩余播放时间：--:--")
        self.playback_log.clear()

    def auto_extract_iframe(self):
        """自动提取iframe地址并加载"""
        self.status_label.setText("状态：正在提取iframe地址...")
        if not self.is_page_loaded:
            QMessageBox.information(self, "提示", "主页面尚未加载完成，正在等待...")
            return

        extract_js = """
            var myCourseIframe = document.getElementById('myCourse');
            myCourseIframe ? myCourseIframe.src : '';
        """
        def handle_extract(result):
            if result and result.strip():
                self.load_url_directly(result.strip())
                self.status_label.setText(f"状态：正在加载iframe地址...")
                self.log_playback(f"开始加载iframe地址：{result.strip()}")
                QMessageBox.information(self, "成功", f"已开始加载iframe地址：\n{result.strip()}\n（跨域限制已绕过）")
            else:
                QMessageBox.warning(self, "失败", "未找到myCourse iframe！请手动在开发者工具中复制iframe地址")
        self.web_view.page().runJavaScript(extract_js, handle_extract)

    def on_main_page_loaded(self, success):
        """页面加载完成回调（移除动态检测）"""
        if success:
            self.is_page_loaded = True
            self.extract_btn.setEnabled(True)  # 直接启用手动提取按钮
            if "plugservice-v3.ylxue.net" in self.web_view.url().toString():
                self.status_label.setText("状态：iframe页面加载完成，可手动提取课程数据")
                self.log_playback("iframe页面加载完成，等待手动提取课程数据")
            else:
                self.status_label.setText("状态：主页面加载完成！点击「一键提取iframe」解决跨域")
                self.log_playback("主页面加载完成")
        else:
            self.status_label.setText("状态：页面加载失败！")
            self.log_playback("页面加载失败")
            QMessageBox.warning(self, "加载失败", "目标网页无法加载，请检查网址或网络")

    def get_course_list_region(self):
        """获取课程列表区域的屏幕坐标"""
        region_js = """
            (function() {
                var list1 = document.querySelector('.list1');
                if (!list1) return null;
                var rect = list1.getBoundingClientRect();
                return {
                    x: rect.left,
                    y: rect.top,
                    width: rect.width,
                    height: rect.height
                };
            })();
        """
        def handle_region(result):
            if result:
                qt_rect = self.web_view.rect()
                web_view_pos = self.web_view.mapToGlobal(QPoint(0, 0))
                self.screenshot_region = (
                    int(web_view_pos.x() + result['x']),
                    int(web_view_pos.y() + result['y']),
                    int(result['width']),
                    int(result['height'])
                )
                self.log_playback(f"获取课程列表截图区域：{self.screenshot_region}")
            else:
                web_view_pos = self.web_view.mapToGlobal(QPoint(0, 0))
                self.screenshot_region = (
                    int(web_view_pos.x()),
                    int(web_view_pos.y()),
                    int(self.web_view.width()),
                    int(self.web_view.height())
                )
                self.log_playback(f"未精准获取列表区域，截取整个浏览器：{self.screenshot_region}")
        self.web_view.page().runJavaScript(region_js, handle_region)

    def get_playback_region(self):
        """获取播放页面区域的屏幕坐标"""
        region_js = """
            (function() {
                var player = document.querySelector('#player, .player, .video-container');
                if (!player) return null;
                var rect = player.getBoundingClientRect();
                return {
                    x: rect.left,
                    y: rect.top,
                    width: rect.width,
                    height: rect.height
                };
            })();
        """
        def handle_region(result):
            if result:
                qt_rect = self.web_view.rect()
                web_view_pos = self.web_view.mapToGlobal(QPoint(0, 0))
                self.playback_region = (
                    int(web_view_pos.x() + result['x']),
                    int(web_view_pos.y() + result['y']),
                    int(result['width']),
                    int(result['height'])
                )
                self.log_playback(f"获取播放区域截图坐标：{self.playback_region}")
            else:
                web_view_pos = self.web_view.mapToGlobal(QPoint(0, 0))
                self.playback_region = (
                    int(web_view_pos.x()),
                    int(web_view_pos.y()),
                    int(self.web_view.width()),
                    int(self.web_view.height())
                )
                self.log_playback(f"未找到播放容器，截取整个浏览器：{self.playback_region}")
        self.web_view.page().runJavaScript(region_js, handle_region)

    def extract_course_data(self):
        """手动提取课程数据"""
        if not self.is_page_loaded:
            QMessageBox.warning(self, "提示", "页面尚未加载完成！")
            return

        self.status_label.setText("状态：正在提取课程数据...")
        self.log_playback("开始提取课程数据")

        js_script = """
            (function() {
                var courseItems = document.querySelectorAll('.list1 .item');
                var allCourses = [];
                
                courseItems.forEach(function(item) {
                    var course = {};
                    var titleEl = item.querySelector('.title.text-line-1');
                    course.title = titleEl ? titleEl.textContent.trim() : '未知课程';
                    
                    var imgEl = item.querySelector('.image img');
                    course.img_url = imgEl ? imgEl.src : '无图片';
                    
                    var infoContainer = item.querySelector('.flex.mt20');
                    if (infoContainer) {
                        var infoTags = infoContainer.querySelectorAll('.el-tag__content');
                        var infoLabels = infoContainer.querySelectorAll('lable');
                        
                        for (var i = 0; i < infoLabels.length; i++) {
                            var labelText = infoLabels[i].textContent.trim();
                            var tagText = infoTags[i] ? infoTags[i].textContent.trim() : '--';
                            
                            if (labelText.includes('学习年度')) {
                                course.year = tagText;
                            } else if (labelText.includes('科目类型')) {
                                course.type = tagText;
                            } else if (labelText.includes('学时')) {
                                course.hours = tagText === '--' ? 0 : parseFloat(tagText);
                            } else if (labelText.includes('课程进度')) {
                                course.progress = tagText;
                            } else if (labelText.includes('课后检测分数')) {
                                course.score = tagText;
                            }
                        }
                    }
                    
                    course.year = course.year || '未知';
                    course.type = course.type || '未知';
                    course.hours = course.hours || 0;
                    course.progress = course.progress || '0%';
                    course.score = course.score || '--';
                    
                    if (course.title !== '未知课程') {
                        allCourses.push(course);
                    }
                });
                
                return JSON.stringify(allCourses);
            })();
        """
        def handle_result(result):
            if result:
                try:
                    self.course_data = json.loads(result)
                    if len(self.course_data) > 0:
                        self.is_data_extracted = True
                        self.stat_btn.setEnabled(True)
                        self.init_playback_btn.setEnabled(True)
                        # 提取课程列表区域坐标（为后续图像识别做准备）
                        self.get_course_list_region()
                        self.status_label.setText(f"状态：成功提取 {len(self.course_data)} 条课程数据！")
                        self.log_playback(f"成功提取 {len(self.course_data)} 条课程数据")
                    else:
                        self.status_label.setText("状态：未提取到有效数据！")
                        self.log_playback("未提取到有效课程数据")
                        QMessageBox.warning(self, "提取失败", "未找到课程数据，请检查页面结构")
                except Exception as e:
                    self.status_label.setText(f"状态：数据解析错误！{str(e)}")
                    self.log_playback(f"数据解析错误：{str(e)}")
                    QMessageBox.warning(self, "解析失败", f"数据解析出错：{str(e)}")
            else:
                self.status_label.setText("状态：提取失败！")
                self.log_playback("课程数据提取失败")
                QMessageBox.warning(self, "提取失败", "未获取到任何数据")
        self.web_view.page().runJavaScript(js_script, handle_result)

    def init_unfinished_courses(self):
        """初始化未完成课程播放列表"""
        if not self.is_data_extracted:
            QMessageBox.warning(self, "提示", "请先提取课程数据！")
            return

        self.unfinished_courses = [c for c in self.course_data if c['progress'] != '100%']
        if len(self.unfinished_courses) == 0:
            self.status_label.setText("状态：所有课程已完成！")
            self.log_playback("所有课程进度均为100%，无需播放")
            QMessageBox.information(self, "提示", "所有课程进度均为100%，无需播放！")
            return

        self.start_playback_btn.setEnabled(True)
        self.status_label.setText(f"状态：已初始化播放列表，共 {len(self.unfinished_courses)} 条未完成课程")
        self.log_playback(f"初始化未完成课程列表，共 {len(self.unfinished_courses)} 条")

        playlist_text = "📋 未完成课程播放列表：\n" + "\n".join([
            f"{i+1}. {c['title']}（进度：{c['progress']}）"
            for i, c in enumerate(self.unfinished_courses)
        ])
        QMessageBox.information(self, "播放列表", playlist_text)

    def start_auto_playback(self):
        """开始自动播放流程"""
        if len(self.unfinished_courses) == 0:
            QMessageBox.warning(self, "提示", "播放列表为空！")
            return

        self.stop_playback_btn.setEnabled(True)
        self.start_playback_btn.setEnabled(False)
        self.status_label.setText("状态：开始自动播放流程...")
        self.log_playback("启动自动播放流程")
        self.play_next_course()

    def stop_auto_playback(self):
        """停止自动播放"""
        if self.playback_thread and self.playback_thread.isRunning():
            self.playback_thread.stop()
            self.playback_thread.wait()

        self.popup_check_timer.stop()
        self.stop_playback_btn.setEnabled(False)
        self.start_playback_btn.setEnabled(True)
        self.status_label.setText("状态：已停止自动播放")
        self.log_playback("停止自动播放流程")

    def play_next_course(self):
        """播放下一个未完成课程"""
        if len(self.unfinished_courses) == 0:
            self.status_label.setText("状态：所有课程播放完成！")
            self.log_playback("所有未完成课程已播放完毕")
            QMessageBox.information(self, "完成", "所有未完成课程已播放完毕！")
            self.stop_playback_btn.setEnabled(False)
            return

        self.current_playing_course = self.unfinished_courses[0]
        self.status_label.setText(f"状态：正在定位课程：{self.current_playing_course['title']}")
        self.log_playback(f"开始定位课程：{self.current_playing_course['title']}")

        # 图像识别定位并点击课程
        self.click_course_by_image_recognition()

    def click_course_by_image_recognition(self):
        """图像识别定位课程名称并模拟鼠标点击（报错则停止播放）"""
        course_title = self.current_playing_course['title']
        self.log_playback(f"开始图像识别定位：{course_title}")

        if not self.screenshot_region:
            self.get_course_list_region()
            time.sleep(1)

        try:
            x, y, w, h = self.screenshot_region
            screenshot = ImageGrab.grab(bbox=(x, y, x+w, y+h))
            screenshot_cv = cv2.cvtColor(np.array(screenshot), cv2.COLOR_RGB2BGR)
            self.log_playback(f"截取课程列表区域截图：{x},{y} → {x+w},{y+h}")

            # 模板匹配
            match_pos = self.match_course_by_template(screenshot, course_title)
            if match_pos:
                screen_x = x + match_pos[0]
                screen_y = y + match_pos[1]
                self.log_playback(f"模板匹配找到课程位置：({screen_x}, {screen_y})")
            else:
                # 仅当Tesseract可用时才尝试OCR
                if not self.tesseract_available:
                    raise Exception("Tesseract-OCR不可用，模板匹配失败且无法使用OCR兜底")

                self.log_playback("模板匹配失败，尝试OCR文字识别")
                match_pos = self.match_course_by_ocr(screenshot_cv, course_title)
                if not match_pos:
                    raise Exception(f"OCR未找到课程：{course_title}")

                screen_x = x + match_pos[0]
                screen_y = y + match_pos[1]
                self.log_playback(f"OCR找到课程位置：({screen_x}, {screen_y})")

            # 模拟鼠标点击
            click_x = screen_x + 20
            click_y = screen_y + 15
            self.log_playback(f"模拟鼠标点击：({click_x}, {click_y})")

            pyautogui.moveTo(click_x, click_y, duration=0.5)
            pyautogui.click()
            self.status_label.setText(f"状态：已点击课程 {course_title}，等待播放页加载...")
            self.log_playback(f"成功点击课程 {course_title} 的图像位置")

            QTimer.singleShot(6000, self.parse_learning_iframe_duration)

        except Exception as e:
            error_msg = f"课程定位失败：{str(e)}"
            self.log_playback(error_msg)
            self.status_label.setText(f"状态：播放出错！{error_msg}")
            QMessageBox.critical(self, "播放失败", error_msg)
            # 报错时停止自动播放
            self.stop_auto_playback()

    def match_course_by_template(self, screenshot, course_title):
        """模板匹配课程名称"""
        try:
            temp_img = Image.new('RGB', (200, 40), (255, 255, 255))
            from PIL import ImageDraw, ImageFont
            draw = ImageDraw.Draw(temp_img)
            font = ImageFont.truetype("msyh.ttc", 16)
            draw.text((10, 10), course_title, font=font, fill=(0, 0, 0))
            temp_img_cv = cv2.cvtColor(np.array(temp_img), cv2.COLOR_RGB2BGR)
            temp_gray = cv2.cvtColor(temp_img_cv, cv2.COLOR_BGR2GRAY)
            screenshot_gray = cv2.cvtColor(np.array(screenshot), cv2.COLOR_RGB2GRAY)

            result = cv2.matchTemplate(screenshot_gray, temp_gray, cv2.TM_CCOEFF_NORMED)
            min_val, max_val, min_loc, max_loc = cv2.minMaxLoc(result)

            if max_val >= MATCH_THRESHOLD:
                return max_loc
            else:
                raise Exception(f"模板匹配相似度：{max_val}（低于阈值{MATCH_THRESHOLD}）")
        except Exception as e:
            self.log_playback(f"模板匹配出错：{str(e)}")
            return None

    def match_course_by_ocr(self, screenshot_cv, course_title):
        """OCR识别课程名称"""
        try:
            gray = cv2.cvtColor(screenshot_cv, cv2.COLOR_BGR2GRAY)
            _, thresh = cv2.threshold(gray, 127, 255, cv2.THRESH_BINARY_INV)
            data = pytesseract.image_to_data(thresh, lang='chi_sim', output_type=pytesseract.Output.DICT)
            text_list = data['text']
            x_list = data['left']
            y_list = data['top']

            for i, text in enumerate(text_list):
                if course_title in text or text in course_title:
                    return (x_list[i], y_list[i])
            raise Exception(f"OCR未识别到课程名称：{course_title}")
        except Exception as e:
            self.log_playback(f"OCR识别出错：{str(e)}")
            return None

    def parse_learning_iframe_duration(self):
        """解析learningPlay iframe的总时长"""
        try:
            extract_iframe_js = """
                var playIframe = document.getElementById('learningPlay');
                playIframe ? playIframe.src : '';
            """
            def handle_extract(src):
                if not src:
                    raise Exception("未找到learningPlay iframe！")

                self.log_playback(f"提取learningPlay iframe地址：{src}")
                self.web_view.setUrl(QUrl(src))

                def parse_duration():
                    duration_js = """
                        (function() {
                            var listClasses = document.getElementById('listClasses');
                            if (!listClasses) return 0;
                            
                            var items = listClasses.querySelectorAll('.item');
                            var totalSeconds = 0;
                            
                            function parseTime(timeStr) {
                                var parts = timeStr.split(':');
                                if (parts.length !== 2) return 0;
                                var mins = parseInt(parts[0]);
                                var secs = parseInt(parts[1]);
                                return mins * 60 + secs;
                            }
                            
                            items.forEach(function(item) {
                                var timeEl = item.querySelector('.text-line-1.flex-no-shrink');
                                if (timeEl && timeEl.textContent.includes('时长：')) {
                                    var timeStr = timeEl.textContent.replace('时长：', '').trim();
                                    totalSeconds += parseTime(timeStr);
                                }
                            });
                            
                            return totalSeconds;
                        })();
                    """
                    def handle_duration(total_seconds):
                        if total_seconds <= 0:
                            raise Exception("未解析到有效时长！")

                        self.log_playback(f"解析到总时长：{total_seconds}秒（{PlaybackThread.format_time(total_seconds)}）")
                        # 调用图像识别点击bigplay.png
                        self.click_bigplay_by_image_recognition(total_seconds)

                    self.web_view.page().runJavaScript(duration_js, handle_duration)

                QTimer.singleShot(5000, parse_duration)

            self.web_view.page().runJavaScript(extract_iframe_js, handle_extract)
        except Exception as e:
            error_msg = f"解析播放时长失败：{str(e)}"
            self.log_playback(error_msg)
            self.status_label.setText(f"状态：播放出错！{error_msg}")
            QMessageBox.critical(self, "播放失败", error_msg)
            self.stop_auto_playback()

    def click_bigplay_by_image_recognition(self, total_seconds):
        """图像识别定位bigplay.png并模拟鼠标点击（报错则停止播放）"""
        self.status_label.setText("状态：正在定位bigplay.png播放按钮...")
        self.log_playback("开始图像识别定位bigplay.png")

        try:
            # 1. 获取播放区域坐标
            if not self.playback_region:
                self.get_playback_region()
                time.sleep(1)

            # 2. 加载bigplay模板图片
            if not cv2.haveImageReader(BIGPLAY_TEMPLATE_PATH):
                raise Exception(f"未找到bigplay模板图片：{BIGPLAY_TEMPLATE_PATH}")

            bigplay_template = cv2.imread(BIGPLAY_TEMPLATE_PATH, 0)
            template_h, template_w = bigplay_template.shape[:2]
            self.log_playback(f"加载bigplay模板：{BIGPLAY_TEMPLATE_PATH}（尺寸：{template_w}x{template_h}）")

            # 3. 截取播放区域截图
            x, y, w, h = self.playback_region
            screenshot = ImageGrab.grab(bbox=(x, y, x+w, y+h))
            screenshot_cv = cv2.cvtColor(np.array(screenshot), cv2.COLOR_RGB2BGR)
            screenshot_gray = cv2.cvtColor(screenshot_cv, cv2.COLOR_BGR2GRAY)
            self.log_playback(f"截取播放区域截图：{x},{y} → {x+w},{y+h}")

            # 4. 模板匹配bigplay.png
            result = cv2.matchTemplate(screenshot_gray, bigplay_template, cv2.TM_CCOEFF_NORMED)
            min_val, max_val, min_loc, max_loc = cv2.minMaxLoc(result)

            if max_val < MATCH_THRESHOLD:
                raise Exception(f"bigplay.png匹配失败：相似度{max_val:.2f}（低于阈值{MATCH_THRESHOLD}）")

            # 5. 计算点击位置（模板中心）
            match_x = max_loc[0] + template_w // 2
            match_y = max_loc[1] + template_h // 2
            screen_x = x + match_x
            screen_y = y + match_y
            self.log_playback(f"模板匹配找到bigplay.png：相似度{max_val:.2f}，位置({screen_x}, {screen_y})")

            # 6. 模拟鼠标点击
            pyautogui.moveTo(screen_x, screen_y, duration=0.5)
            pyautogui.click()
            self.status_label.setText(f"状态：已点击bigplay.png，开始倒计时 {PlaybackThread.format_time(total_seconds)}")
            self.log_playback(f"成功点击bigplay.png，启动倒计时（{total_seconds}秒）")

            # 7. 启动弹窗检测和倒计时线程
            self.popup_check_count = 0
            self.popup_check_timer.start(1000)

            self.playback_thread = PlaybackThread(self.web_view, total_seconds)
            self.playback_thread.update_progress.connect(self.update_playback_progress)
            self.playback_thread.update_status.connect(self.update_playback_status)
            self.playback_thread.playback_finished.connect(self.on_playback_finished)
            self.playback_thread.start()

        except Exception as e:
            error_msg = f"定位bigplay.png失败：{str(e)}"
            self.log_playback(error_msg)
            self.status_label.setText(f"状态：播放出错！{error_msg}")
            QMessageBox.critical(self, "播放失败", error_msg)
            self.stop_auto_playback()

    def check_and_handle_popup(self):
        """检测并处理tanchuang.png弹窗"""
        try:
            self.popup_check_count += 1
            self.log_playback(f"检测弹窗（第{self.popup_check_count}次）")

            check_popup_js = """
                (function() {
                    var popupImg = document.querySelector('img[src*="tanchuang.png"]');
                    if (popupImg) {
                        popupImg.click();
                        console.log('点击弹窗继续播放：tanchuang.png');
                        return true;
                    }
                    var popupBtn = document.querySelector('.popup-btn, .continue-btn, [class*="continue"]');
                    if (popupBtn) {
                        popupBtn.click();
                        console.log('点击备用弹窗继续按钮');
                        return true;
                    }
                    return false;
                })();
            """
            def handle_check(result):
                if result:
                    self.log_playback("检测到弹窗并点击继续播放")
                    self.popup_check_timer.stop()

                    QTimer.singleShot(30 * 1000, lambda: self.popup_check_timer.start(1000))
                    self.log_playback("30秒后将再次检测弹窗")

                    QTimer.singleShot(15 * 60 * 1000, lambda: self.popup_check_timer.start(1000))
                    self.log_playback("15分钟后将再次检测弹窗")
                else:
                    if self.popup_check_count >= 3:
                        self.popup_check_timer.stop()
                        self.log_playback("3次检测未发现弹窗，停止检测")

            self.web_view.page().runJavaScript(check_popup_js, handle_check)
        except Exception as e:
            error_msg = f"弹窗检测失败：{str(e)}"
            self.log_playback(error_msg)
            self.status_label.setText(f"状态：播放出错！{error_msg}")
            QMessageBox.critical(self, "播放失败", error_msg)
            self.stop_auto_playback()

    def update_playback_progress(self, progress, remaining_time):
        """更新播放进度"""
        self.playback_progress.setValue(progress)
        self.remaining_time_label.setText(f"剩余播放时间：{remaining_time}")

    def update_playback_status(self, status):
        """更新播放状态"""
        self.status_label.setText(f"状态：{status}")
        self.log_playback(status)

    def on_playback_finished(self):
        """播放完成处理"""
        try:
            self.popup_check_timer.stop()
            self.status_label.setText("状态：当前课程播放完成，标记为已完成")
            self.log_playback(f"课程 {self.current_playing_course['title']} 播放完成")

            self.unfinished_courses.pop(0)

            self.log_playback("开始返回页面（共3次）")
            for i in range(3):
                self.web_view.back()
                time.sleep(1)
                self.log_playback(f"返回页面第{i+1}次")

            QTimer.singleShot(2000, self.play_next_course)
        except Exception as e:
            error_msg = f"播放完成后处理失败：{str(e)}"
            self.log_playback(error_msg)
            self.status_label.setText(f"状态：播放出错！{error_msg}")
            QMessageBox.critical(self, "播放失败", error_msg)
            self.stop_auto_playback()

    def show_statistics(self):
        """展示统计结果"""
        if not self.is_data_extracted or len(self.course_data) == 0:
            QMessageBox.warning(self, "统计失败", "暂无有效课程数据！")
            return

        self.status_label.setText("状态：正在统计数据...")
        total_courses = len(self.course_data)
        total_hours = sum([course['hours'] for course in self.course_data])
        year_dist = {}
        type_dist = {}
        progress_dist = {}
        completed_courses = 0
        scored_courses = 0
        scores = []

        for course in self.course_data:
            year_dist[course['year']] = year_dist.get(course['year'], 0) + 1
            type_dist[course['type']] = type_dist.get(course['type'], 0) + 1
            progress_dist[course['progress']] = progress_dist.get(course['progress'], 0) + 1
            if course['progress'] == '100%':
                completed_courses += 1
            if course['score'] != '--':
                scored_courses += 1
                if course['score'].replace('.', '').isdigit():
                    scores.append(float(course['score']))

        avg_score = round(sum(scores)/len(scores), 2) if scores else 0

        stat_dialog = QDialog(self)
        stat_dialog.setWindowTitle("课程数据统计结果")
        stat_dialog.setGeometry(200, 200, 900, 700)

        overview_text = f"""
        <h2>📊 课程数据统计概览</h2>
        <p><b>课程总数：</b>{total_courses} 条</p>
        <p><b>总学时：</b>{total_hours} 小时</p>
        <p><b>已完成课程：</b>{completed_courses} 条（{round(completed_courses/total_courses*100, 1)}%）</p>
        <p><b>未完成课程：</b>{total_courses - completed_courses} 条</p>
        <p><b>有分数的课程：</b>{scored_courses} 条</p>
        <p><b>平均分：</b>{avg_score} 分</p>
        
        <h3>📅 年度分布</h3>
        {''.join([f"<p>• {k}：{v} 条（{round(v/total_courses*100, 1)}%）</p>" for k, v in year_dist.items()])}
        
        <h3>📚 类型分布</h3>
        {''.join([f"<p>• {k}：{v} 条（{round(v/total_courses*100, 1)}%）</p>" for k, v in type_dist.items()])}
        
        <h3>⏳ 进度分布</h3>
        {''.join([f"<p>• {k}：{v} 条（{round(v/total_courses*100, 1)}%）</p>" for k, v in progress_dist.items()])}
        """
        overview_label = QLabel(overview_text)
        overview_label.setWordWrap(True)

        table = QTableWidget()
        table.setColumnCount(7)
        table.setHorizontalHeaderLabels(["课程名称", "学习年度", "科目类型", "学时", "进度", "检测分数", "图片链接"])
        table.setRowCount(total_courses)
        for row, course in enumerate(self.course_data):
            table.setItem(row, 0, QTableWidgetItem(course['title']))
            table.setItem(row, 1, QTableWidgetItem(course['year']))
            table.setItem(row, 2, QTableWidgetItem(course['type']))
            table.setItem(row, 3, QTableWidgetItem(str(course['hours'])))
            table.setItem(row, 4, QTableWidgetItem(course['progress']))
            table.setItem(row, 5, QTableWidgetItem(course['score']))
            table.setItem(row, 6, QTableWidgetItem(course['img_url']))
        table.horizontalHeader().setStretchLastSection(True)
        table.resizeColumnsToContents()

        layout = QVBoxLayout(stat_dialog)
        layout.addWidget(overview_label)
        layout.addWidget(table)
        stat_dialog.exec_()
        self.status_label.setText("状态：统计完成！")

# ------------------------ 主程序入口 ------------------------ #
if __name__ == "__main__":
    app = QApplication(sys.argv)
    app.setApplicationName("课程自动播放系统（手动提取+容错版）")
    app.setApplicationVersion("4.4")
    window = CourseAutoPlayer()
    window.show()
    sys.exit(app.exec_())
