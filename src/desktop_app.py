from __future__ import annotations

import json
import logging
import sys
from datetime import datetime, timedelta
from pathlib import Path
from urllib.parse import quote

from PySide6.QtCore import QLockFile, QProcess, QTimer, Qt, QUrl
from PySide6.QtGui import QColor, QDesktopServices, QIcon, QPainter, QPixmap
from PySide6.QtWidgets import (
    QApplication,
    QCheckBox,
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QFormLayout,
    QGridLayout,
    QGroupBox,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QMainWindow,
    QMenu,
    QMessageBox,
    QPushButton,
    QSpinBox,
    QSystemTrayIcon,
    QTabWidget,
    QTextEdit,
    QVBoxLayout,
    QWidget,
)

from .app_paths import AppPaths
from .config_manager import ConfigManager
from .credential_store import CredentialStore
from .local_api import LocalApiServer
from .logger_config import setup_logging
from .mail_service import MailService
from .mail_worker import MailWorkerClient
from .startup import set_start_with_windows
from .storage import Storage
from .version import APP_VERSION


logger = logging.getLogger(__name__)
RESULT_PREFIX = "OUTLOOKSYNC_RESULT="


def resource_path(relative: str) -> Path:
    if getattr(sys, "frozen", False):
        base = Path(getattr(sys, "_MEIPASS", Path(sys.executable).parent))
    else:
        base = Path(__file__).resolve().parent.parent
    return base / relative


def status_icon(color: str) -> QIcon:
    pixmap = QPixmap(str(resource_path("assets/outlooksync-icon-512.png")))
    pixmap = pixmap.scaled(
        32, 32, Qt.KeepAspectRatio, Qt.SmoothTransformation
    )
    painter = QPainter(pixmap)
    painter.setRenderHint(QPainter.Antialiasing)
    painter.setBrush(QColor(color))
    painter.setPen(QColor("#ffffff"))
    painter.drawEllipse(22, 22, 9, 9)
    painter.end()
    return QIcon(pixmap)


def google_caldav_url(username: str) -> str:
    calendar_id = quote(username.strip(), safe="")
    return (
        f"https://apidata.googleusercontent.com/caldav/v2/{calendar_id}/events"
        if calendar_id
        else ""
    )


class SettingsDialog(QDialog):
    def __init__(self, manager: ConfigManager, parent=None) -> None:
        super().__init__(parent)
        self.manager = manager
        self.config = manager.load()
        self.outlook_verified = False
        self.google_verified_signature: tuple[str, str, str] | None = None
        self.setWindowTitle(f"OutlookSync v{APP_VERSION} 设置")
        self.setMinimumSize(640, 460)
        layout = QVBoxLayout(self)
        tabs = QTabWidget()
        layout.addWidget(tabs)

        self.profile = QLineEdit(self.config["outlook"].get("profile_name", ""))
        self.profile.setPlaceholderText("通常留空，使用 Outlook 默认配置文件")
        self.outlook_status = QLabel("尚未测试")
        outlook_test = QPushButton("测试 Outlook 连接")
        outlook_test.clicked.connect(self.test_outlook)
        outlook_page = QWidget()
        outlook_layout = QFormLayout(outlook_page)
        outlook_layout.addRow("Outlook 配置文件（可留空）", self.profile)
        outlook_layout.addRow("连接状态", self.outlook_status)
        outlook_layout.addRow(outlook_test)
        tabs.addTab(outlook_page, "Outlook")

        self.username = QLineEdit(self.config["target"].get("username", ""))
        self.username.setPlaceholderText("Google 账号，例如 you@example.com")
        self.password = QLineEdit(self.config["target"].get("password", ""))
        self.password.setEchoMode(QLineEdit.Password)
        self.password.setPlaceholderText("Google 应用专用密码，不能使用登录密码")
        self.password_status = QLabel(
            "已保存（便携配置明文）"
            if self.password.text()
            else "尚未保存，首次设置必须填写"
        )
        self.calendar = QComboBox()
        self.calendar.setEditable(True)
        current_calendar = self.config["target"].get("calendar_name", "")
        if current_calendar:
            self.calendar.addItem(current_calendar)
        self.url = QLineEdit(self.config["target"].get("caldav_url", ""))
        self.url.setPlaceholderText("留空时根据 Google 账号自动生成")
        advanced = QGroupBox("高级设置")
        advanced.setCheckable(True)
        advanced.setChecked(bool(self.url.text()))
        advanced_layout = QFormLayout(advanced)
        advanced_layout.addRow("CalDAV URL", self.url)
        self.google_status = QLabel("尚未测试")
        google_test = QPushButton("测试连接并刷新日历")
        google_test.clicked.connect(self.test_google)
        google_page = QWidget()
        google_layout = QVBoxLayout(google_page)
        google_form = QFormLayout()
        google_form.addRow("Google 账号（必填）", self.username)
        google_form.addRow("应用专用密码（必填）", self.password)
        google_form.addRow("密码状态", self.password_status)
        google_form.addRow("目标日历（必填）", self.calendar)
        google_layout.addLayout(google_form)
        google_layout.addWidget(advanced)
        google_layout.addWidget(self.google_status)
        google_layout.addWidget(google_test)
        google_layout.addStretch()
        tabs.addTab(google_page, "Google Calendar")

        self.days_past = QSpinBox()
        self.days_past.setRange(0, 3650)
        self.days_past.setValue(int(self.config["outlook"]["sync_days_past"]))
        self.days_future = QSpinBox()
        self.days_future.setRange(1, 3650)
        self.days_future.setValue(int(self.config["outlook"]["sync_days_future"]))
        self.interval = QSpinBox()
        self.interval.setRange(1, 1440)
        self.interval.setValue(int(self.config["sync"]["interval_minutes"]))
        self.notifications = QCheckBox()
        self.notifications.setChecked(
            bool(self.config["desktop"].get("notifications", True))
        )
        self.startup = QCheckBox()
        self.startup.setChecked(
            bool(self.config["desktop"].get("start_with_windows", False))
        )
        data_path = QLabel(str(self.manager.paths.root))
        data_path.setWordWrap(True)
        open_data = QPushButton("打开数据目录")
        open_data.clicked.connect(
            lambda: QDesktopServices.openUrl(
                QUrl.fromLocalFile(str(self.manager.paths.root))
            )
        )
        open_logs = QPushButton("打开日志目录")
        open_logs.clicked.connect(
            lambda: QDesktopServices.openUrl(
                QUrl.fromLocalFile(str(self.manager.paths.log_dir))
            )
        )
        directory_buttons = QHBoxLayout()
        directory_buttons.addWidget(open_data)
        directory_buttons.addWidget(open_logs)
        directory_buttons.addStretch()
        software_page = QWidget()
        software_layout = QFormLayout(software_page)
        software_layout.addRow("同步过去天数", self.days_past)
        software_layout.addRow("同步未来天数", self.days_future)
        software_layout.addRow("同步间隔（分钟）", self.interval)
        software_layout.addRow("桌面通知", self.notifications)
        software_layout.addRow("开机启动", self.startup)
        software_layout.addRow("运行模式", QLabel("便携模式"))
        software_layout.addRow("数据目录", data_path)
        software_layout.addRow(directory_buttons)
        tabs.addTab(software_page, "软件")

        api_cfg = self.config.get("api") or {}
        self.api_port = QSpinBox()
        self.api_port.setRange(0, 65535)
        self.api_port.setValue(int(api_cfg.get("port", 18765)))
        self.remote_base_url = QLineEdit(str(api_cfg.get("remote_base_url") or ""))
        self.remote_base_url.setPlaceholderText(
            "例如 https://your-windows-host.tailnet.ts.net"
        )
        api_note = QLabel(
            "服务始终仅绑定 127.0.0.1（默认端口 18765，设为 0 则使用随机端口）。"
            "修改端口将在下次重启 OutlookSync 后生效；远端访问请通过 Tailscale Serve 映射 HTTPS。"
        )
        api_note.setWordWrap(True)
        api_page = QWidget()
        api_layout = QFormLayout(api_page)
        api_layout.addRow("API 本地端口", self.api_port)
        api_layout.addRow("远端 HTTPS 地址", self.remote_base_url)
        api_layout.addRow(api_note)
        tabs.addTab(api_page, "远端与 API")

        buttons = QDialogButtonBox(
            QDialogButtonBox.Save | QDialogButtonBox.Cancel
        )
        buttons.button(QDialogButtonBox.Save).setText("保存")
        buttons.button(QDialogButtonBox.Cancel).setText("取消")
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)

        self.profile.textChanged.connect(self._invalidate_outlook)
        for field in (self.username, self.password, self.url):
            field.textChanged.connect(self._invalidate_google)
        self.calendar.currentTextChanged.connect(self._invalidate_google)

    def _invalidate_outlook(self) -> None:
        self.outlook_verified = False
        self.outlook_status.setText("配置已更改，请重新测试")

    def _google_signature(self) -> tuple[str, str, str]:
        return (
            self.username.text().strip(),
            self.password.text(),
            self.url.text().strip() or google_caldav_url(self.username.text()),
        )

    def _invalidate_google(self) -> None:
        self.google_verified_signature = None
        self.google_status.setText("配置已更改，请重新测试")
        self.password_status.setText(
            "将以明文保存到便携配置"
            if self.password.text()
            else "尚未填写"
        )

    def test_outlook(self) -> None:
        import pythoncom

        from .outlook_reader import OutlookReader

        QApplication.setOverrideCursor(Qt.WaitCursor)
        pythoncom.CoInitialize()
        try:
            reader = OutlookReader(self.profile.text().strip())
            if not reader.connect():
                raise RuntimeError("无法连接经典 Outlook")
            calendar_name = str(getattr(reader.calendar, "Name", "默认日历"))
            self.outlook_verified = True
            self.outlook_status.setText(f"连接成功：{calendar_name}")
        except Exception as exc:
            self.outlook_verified = False
            self.outlook_status.setText("连接失败")
            QMessageBox.warning(self, "Outlook 连接失败", str(exc))
        finally:
            pythoncom.CoUninitialize()
            QApplication.restoreOverrideCursor()

    def test_google(self) -> None:
        import caldav

        username, password, url = self._google_signature()
        if not username or not password:
            QMessageBox.warning(
                self,
                "缺少必填项",
                "请填写 Google 账号和应用专用密码。",
            )
            return
        if not self.url.text().strip():
            self.url.setText(url)
        QApplication.setOverrideCursor(Qt.WaitCursor)
        try:
            client = caldav.DAVClient(
                url=url,
                username=username,
                password=password,
                timeout=30,
            )
            calendars = client.principal().calendars()
            if not calendars:
                raise RuntimeError("账号中没有可用日历")
            current = self.calendar.currentText().strip()
            self.calendar.blockSignals(True)
            self.calendar.clear()
            for calendar in calendars:
                self.calendar.addItem(str(calendar.name))
            if current:
                index = self.calendar.findText(current)
                if index >= 0:
                    self.calendar.setCurrentIndex(index)
            self.calendar.blockSignals(False)
            self.google_verified_signature = self._google_signature()
            self.google_status.setText(f"连接成功，发现 {len(calendars)} 个日历")
        except Exception as exc:
            self.google_verified_signature = None
            self.google_status.setText("连接失败")
            QMessageBox.warning(self, "Google Calendar 连接失败", str(exc))
        finally:
            QApplication.restoreOverrideCursor()

    def accept(self) -> None:
        remote_url = self.remote_base_url.text().strip().rstrip("/")
        if remote_url and not remote_url.startswith("https://"):
            QMessageBox.warning(
                self,
                "无法保存",
                "远端 HTTPS 地址必须以 https:// 开头。",
            )
            return
        username, password, url = self._google_signature()
        calendar_name = self.calendar.currentText().strip()
        missing = []
        if not username:
            missing.append("Google 账号")
        if not password:
            missing.append("应用专用密码")
        if not calendar_name:
            missing.append("目标日历")
        if missing:
            QMessageBox.warning(
                self,
                "无法保存",
                "请先填写：" + "、".join(missing),
            )
            return
        if not self.outlook_verified:
            QMessageBox.warning(self, "无法保存", "请先测试 Outlook 连接。")
            return
        if self.google_verified_signature != self._google_signature():
            QMessageBox.warning(
                self,
                "无法保存",
                "请先测试 Google Calendar 连接。",
            )
            return
        patch = {
            "outlook": {
                "profile_name": self.profile.text().strip(),
                "sync_days_past": self.days_past.value(),
                "sync_days_future": self.days_future.value(),
            },
            "target": {
                "provider": "google",
                "caldav_url": url,
                "username": username,
                "password": password,
                "calendar_name": calendar_name,
            },
            "sync": {"interval_minutes": self.interval.value()},
            "desktop": {
                "notifications": self.notifications.isChecked(),
                "start_with_windows": self.startup.isChecked(),
            },
            "api": {
                "port": self.api_port.value(),
                "remote_base_url": remote_url,
            },
        }
        self.manager.update(patch)
        set_start_with_windows(self.startup.isChecked())
        super().accept()


class MainWindow(QMainWindow):
    def __init__(
        self,
        paths: AppPaths,
        config_manager: ConfigManager,
        storage: Storage,
        mail_service: MailService,
        api: LocalApiServer | None = None,
        credentials: CredentialStore | None = None,
    ) -> None:
        super().__init__()
        self.paths = paths
        self.config_manager = config_manager
        self.storage = storage
        self.mail_service = mail_service
        self.api = api
        self.credentials = credentials
        self.paused = False
        self.quitting = False
        self.next_sync = datetime.now()
        self.process: QProcess | None = None
        self.process_output = ""
        self.setWindowTitle(f"OutlookSync v{APP_VERSION}")
        self.resize(780, 540)

        tabs = QTabWidget()
        tabs.addTab(self._build_status_tab(), "状态")
        tabs.addTab(self._build_approval_tab(), "邮件审批")
        self.setCentralWidget(tabs)

        self.tray = QSystemTrayIcon(status_icon("#607d8b"), self)
        self.tray.setToolTip(f"OutlookSync v{APP_VERSION} · 正在启动")
        menu = QMenu()
        menu.addAction("打开面板", self.show_window)
        menu.addAction("打开管理页 (Agent 与审计)", self.open_admin_console)
        menu.addAction("立即同步", self.start_sync)
        self.pause_action = menu.addAction("暂停", self.toggle_pause)
        menu.addAction("设置", self.open_settings)
        menu.addAction("打开日志", self.open_logs)
        menu.addSeparator()
        menu.addAction("退出", self.quit_application)
        self.tray.setContextMenu(menu)
        self.tray.activated.connect(self._tray_activated)
        self.tray.show()

        self.timer = QTimer(self)
        self.timer.setInterval(1000)
        self.timer.timeout.connect(self.tick)
        self.timer.start()
        self.pending_timer = QTimer(self)
        self.pending_timer.setInterval(3000)
        self.pending_timer.timeout.connect(self.refresh_pending)
        self.pending_timer.start()
        self.refresh_latest()
        self.refresh_pending()
        self._refresh_api_info()

    def _build_status_tab(self) -> QWidget:
        widget = QWidget()
        layout = QVBoxLayout(widget)
        grid = QGridLayout()
        self.status_label = QLabel("启动中")
        self.last_label = QLabel("—")
        self.next_label = QLabel("—")
        self.stats_label = QLabel("创建 0 · 更新 0 · 删除 0 · 跳过 0 · 失败 0")
        grid.addWidget(QLabel("当前状态"), 0, 0)
        grid.addWidget(self.status_label, 0, 1)
        grid.addWidget(QLabel("上次同步"), 1, 0)
        grid.addWidget(self.last_label, 1, 1)
        grid.addWidget(QLabel("下次同步"), 2, 0)
        grid.addWidget(self.next_label, 2, 1)
        grid.addWidget(QLabel("同步统计"), 3, 0)
        grid.addWidget(self.stats_label, 3, 1)
        layout.addLayout(grid)

        self.identity_label = QLabel(
            f"版本：{APP_VERSION}\n程序目录：{self.paths.source_root}\n数据目录：{self.paths.root}"
        )
        self.identity_label.setWordWrap(True)
        self.identity_label.setTextInteractionFlags(Qt.TextSelectableByMouse)
        layout.addWidget(self.identity_label)

        self.api_info_label = QLabel("本地 API：未启动")
        self.api_info_label.setWordWrap(True)
        self.api_info_label.setTextInteractionFlags(Qt.TextSelectableByMouse)
        layout.addWidget(self.api_info_label)

        actions = QHBoxLayout()
        sync_button = QPushButton("立即同步")
        sync_button.clicked.connect(self.start_sync)
        admin_button = QPushButton("打开管理页")
        admin_button.clicked.connect(self.open_admin_console)
        passcode_button = QPushButton("复制管理口令")
        passcode_button.clicked.connect(self.copy_admin_passcode)
        settings_button = QPushButton("设置")
        settings_button.clicked.connect(self.open_settings)
        logs_button = QPushButton("打开日志")
        logs_button.clicked.connect(self.open_logs)
        actions.addWidget(sync_button)
        actions.addWidget(admin_button)
        actions.addWidget(passcode_button)
        actions.addWidget(settings_button)
        actions.addWidget(logs_button)
        actions.addStretch()
        layout.addLayout(actions)

        self.log_view = QTextEdit()
        self.log_view.setReadOnly(True)
        self.log_view.setPlaceholderText("最近运行信息")
        layout.addWidget(self.log_view)
        return widget

    def _build_approval_tab(self) -> QWidget:
        widget = QWidget()
        layout = QVBoxLayout(widget)
        layout.addWidget(QLabel("Agent 提交的整理批次必须在这里确认后才会执行。"))
        self.pending_list = QListWidget()
        layout.addWidget(self.pending_list)
        buttons = QHBoxLayout()
        approve = QPushButton("批准并执行")
        approve.clicked.connect(self.approve_selected)
        reject = QPushButton("拒绝")
        reject.clicked.connect(self.reject_selected)
        refresh = QPushButton("刷新")
        refresh.clicked.connect(self.refresh_pending)
        undo = QPushButton("撤销最近已执行批次")
        undo.clicked.connect(self.undo_latest)
        buttons.addWidget(approve)
        buttons.addWidget(reject)
        buttons.addWidget(refresh)
        buttons.addWidget(undo)
        buttons.addStretch()
        layout.addLayout(buttons)
        return widget

    def _refresh_api_info(self) -> None:
        if self.api is None or self.api.port is None:
            self.api_info_label.setText("本地 API：未启动")
            return
        remote_url = self.api.get_remote_base_url() or "未配置"
        self.api_info_label.setText(
            f"本地 API / MCP：http://127.0.0.1:{self.api.port}\n"
            f"远端 HTTPS 地址：{remote_url}"
        )

    def open_admin_console(self) -> None:
        if self.api is None or self.api.port is None:
            QMessageBox.information(self, "管理页", "本地 API 服务尚未启动。")
            return
        QDesktopServices.openUrl(QUrl(self.api.create_admin_login_url()))

    def copy_admin_passcode(self) -> None:
        if self.credentials is None:
            QMessageBox.information(self, "管理口令", "凭证存储不可用。")
            return
        passcode = self.credentials.get_or_create_admin_passcode()
        QApplication.clipboard().setText(passcode)
        QMessageBox.information(
            self,
            "管理口令",
            "已复制管理口令到剪贴板，可在远端或本机浏览器登录 /admin。",
        )

    def tick(self) -> None:
        if self.paused:
            self.next_label.setText("已暂停")
            return
        if self.process is None and datetime.now() >= self.next_sync:
            self.start_sync()
        remaining = max(0, int((self.next_sync - datetime.now()).total_seconds()))
        self.next_label.setText(f"{remaining // 60:02d}:{remaining % 60:02d}")

    def start_sync(self) -> None:
        if self.paused or self.process is not None:
            return
        self.set_status("同步中", "#1976d2")
        process = QProcess(self)
        process.setProcessChannelMode(QProcess.SeparateChannels)
        if getattr(sys, "frozen", False):
            process.setProgram(sys.executable)
            process.setArguments(["--calendar-worker"])
        else:
            entry = Path(__file__).resolve().parent.parent / "outlooksync.py"
            process.setProgram(sys.executable)
            process.setArguments([str(entry), "--calendar-worker"])
        process.readyReadStandardOutput.connect(self._read_process_output)
        process.readyReadStandardError.connect(self._read_process_error)
        process.finished.connect(self._sync_finished)
        self.process_output = ""
        self.process = process
        process.start()

    def _read_process_output(self) -> None:
        if self.process:
            self.process_output += bytes(
                self.process.readAllStandardOutput()
            ).decode("utf-8", errors="replace")

    def _read_process_error(self) -> None:
        if self.process:
            text = bytes(self.process.readAllStandardError()).decode(
                "utf-8", errors="replace"
            )
            if text.strip():
                self.log_view.append(text.strip())

    def _sync_finished(self, exit_code: int, _status) -> None:
        result = None
        for line in self.process_output.splitlines():
            if line.startswith(RESULT_PREFIX):
                try:
                    result = json.loads(line[len(RESULT_PREFIX) :])
                except json.JSONDecodeError:
                    pass
        self.process = None
        if result is None:
            result = self.storage.latest_sync_result()
        config = self.config_manager.load(include_secrets=False)
        self.next_sync = datetime.now() + timedelta(
            minutes=int(config["sync"]["interval_minutes"])
        )
        self.refresh_latest()
        if result and result.get("status") in {"success", "warning"}:
            color = "#2e7d32" if result["status"] == "success" else "#ed6c02"
            self.set_status(
                "同步成功" if result["status"] == "success" else "同步有警告",
                color,
            )
        else:
            self.set_status("同步失败", "#c62828")
        if exit_code != 0:
            self.log_view.append(f"同步进程退出码：{exit_code}")

    def refresh_latest(self) -> None:
        result = self.storage.latest_sync_result()
        if not result:
            return
        self.last_label.setText(
            f"{result.get('finished_at') or result.get('started_at')} · {result['status']}"
        )
        self.stats_label.setText(
            "创建 {created} · 更新 {updated} · 删除 {deleted} · "
            "跳过 {skipped} · 失败 {failed}".format(**result)
        )
        if result.get("errors"):
            self.log_view.setPlainText("\n".join(result["errors"][-20:]))

    def refresh_pending(self) -> None:
        selected = self._selected_batch_id()
        self.pending_list.clear()
        for batch in self.storage.list_pending_batches():
            item = QListWidgetItem(
                f"{batch['created_at']} · {batch['caller']} · "
                f"{len(batch['actions'])} 项操作"
            )
            item.setData(Qt.UserRole, batch["batch_id"])
            self.pending_list.addItem(item)
            if batch["batch_id"] == selected:
                item.setSelected(True)

    def approve_selected(self) -> None:
        batch_id = self._selected_batch_id()
        if not batch_id:
            return
        batch = self.storage.get_action_batch(batch_id)
        answer = QMessageBox.question(
            self,
            "确认邮件整理",
            f"批准执行来自 {batch['caller']} 的 {len(batch['actions'])} 项操作？",
        )
        if answer != QMessageBox.Yes:
            return
        result = self.mail_service.approve_and_execute(batch_id)
        QMessageBox.information(
            self,
            "执行结果",
            f"成功 {result.get('completed', 0)}，失败 {result.get('failed', 0)}",
        )
        self.refresh_pending()

    def reject_selected(self) -> None:
        batch_id = self._selected_batch_id()
        if batch_id:
            self.mail_service.reject(batch_id)
            self.refresh_pending()

    def undo_latest(self) -> None:
        batch = self.storage.latest_undoable_batch()
        if not batch:
            QMessageBox.information(self, "撤销", "没有可撤销的已执行批次。")
            return
        answer = QMessageBox.question(
            self,
            "撤销邮件整理",
            f"撤销批次 {batch['batch_id']} 的已完成操作？",
        )
        if answer != QMessageBox.Yes:
            return
        result = self.mail_service.undo_batch(batch["batch_id"])
        QMessageBox.information(
            self,
            "撤销结果",
            f"成功 {result.get('completed', 0)}，失败 {result.get('failed', 0)}",
        )

    def _selected_batch_id(self) -> str | None:
        item = self.pending_list.currentItem()
        return item.data(Qt.UserRole) if item else None

    def set_status(self, text: str, color: str) -> None:
        self.status_label.setText(text)
        icon = status_icon(color)
        self.tray.setIcon(icon)
        self.tray.setToolTip(f"OutlookSync v{APP_VERSION} · {text}")

    def toggle_pause(self) -> None:
        self.paused = not self.paused
        self.pause_action.setText("恢复" if self.paused else "暂停")
        self.set_status("已暂停" if self.paused else "空闲", "#757575")
        if not self.paused:
            self.next_sync = datetime.now()

    def open_settings(self) -> None:
        if SettingsDialog(self.config_manager, self).exec() == QDialog.Accepted:
            self.next_sync = datetime.now()
            self._refresh_api_info()

    def open_logs(self) -> None:
        QDesktopServices.openUrl(QUrl.fromLocalFile(str(self.paths.log_dir)))

    def show_window(self) -> None:
        # show() alone keeps a minimized window minimized, including after
        # close-to-tray. Restore it before asking Windows to activate it.
        if self.isMinimized():
            self.setWindowState(self.windowState() & ~Qt.WindowMinimized)
        self.show()
        frame = self.frameGeometry()
        screens = QApplication.screens()
        if screens and not any(
            screen.availableGeometry().contains(frame.topLeft())
            for screen in screens
        ):
            screen = QApplication.primaryScreen() or screens[0]
            area = screen.availableGeometry()
            frame.moveCenter(area.center())
            self.move(frame.topLeft())
        self.raise_()
        self.activateWindow()

    def _tray_activated(self, reason) -> None:
        if reason == QSystemTrayIcon.DoubleClick:
            self.show_window()

    def closeEvent(self, event) -> None:
        if self.quitting:
            event.accept()
        else:
            event.ignore()
            self.hide()

    def quit_application(self) -> None:
        self.quitting = True
        QApplication.instance().quit()


def run_desktop() -> int:
    paths = AppPaths.discover()
    paths.ensure()
    credentials = CredentialStore(paths)
    config_manager = ConfigManager(paths, credentials)
    config = config_manager.load()
    sync_config = config.get("sync", {}) or {}
    setup_logging(
        paths.log_dir,
        log_file="desktop.log",
        level=sync_config.get("log_level", "INFO"),
        max_bytes=2 * 1024 * 1024,
        backup_count=2,
    )
    app = QApplication(sys.argv)
    app.setApplicationName("OutlookSync")
    app.setWindowIcon(QIcon(str(resource_path("assets/outlooksync.ico"))))
    app.setQuitOnLastWindowClosed(False)
    if not QSystemTrayIcon.isSystemTrayAvailable():
        QMessageBox.critical(None, "OutlookSync", "当前桌面不支持系统托盘。")
        return 1

    paths.user_state_dir.mkdir(parents=True, exist_ok=True)
    lock = QLockFile(str(paths.service_lock_file))
    lock.setStaleLockTime(30_000)
    if not lock.tryLock(100):
        detail = ""
        try:
            active = json.loads(paths.service_file.read_text(encoding="utf-8"))
            detail = (
                f"\n\n版本：{active.get('app_version', '未知')}"
                f"\n程序目录：{active.get('source_dir', '未知')}"
                f"\n数据目录：{active.get('data_dir', '未知')}"
            )
        except (OSError, ValueError):
            pass
        QMessageBox.information(
            None, "OutlookSync", "当前 Windows 用户已有 OutlookSync 在运行。" + detail
        )
        return 0

    storage = Storage(
        paths.database_file,
        sync_history_days=sync_config.get("history_retention_days", 90),
    )
    worker = MailWorkerClient(config["outlook"].get("profile_name", ""))
    mail_service = MailService(
        worker,
        storage,
        paths,
        int(config["mail"].get("attachment_retention_hours", 24)),
    )
    api_token = credentials.get_or_create_api_token()
    credentials.get_or_create_admin_passcode()
    credentials.get_or_create_session_secret()
    api_cfg = config.get("api", {}) or {}
    api = LocalApiServer(
        mail_service.dispatch,
        api_token,
        paths.runtime_file,
        service_file=paths.service_file,
        source_root=paths.source_root,
        data_root=paths.root,
        port=int(api_cfg.get("port", 18765)),
        storage=storage,
        mail_service=mail_service,
        config_manager=config_manager,
        credential_store=credentials,
        attachment_dir=paths.attachment_dir,
    )
    api.start()
    window = MainWindow(
        paths,
        config_manager,
        storage,
        mail_service,
        api=api,
        credentials=credentials,
    )
    window.hide()
    window.set_status("空闲", "#607d8b")

    exit_code = app.exec()
    api.stop()
    worker.stop()
    lock.unlock()
    return exit_code
