from __future__ import annotations

import json
import logging
import sys
from datetime import datetime, timedelta
from pathlib import Path

from PySide6.QtCore import QLockFile, QProcess, QTimer, Qt, QUrl
from PySide6.QtGui import QColor, QDesktopServices, QIcon, QPainter, QPixmap
from PySide6.QtWidgets import (
    QApplication,
    QCheckBox,
    QDialog,
    QDialogButtonBox,
    QFormLayout,
    QGridLayout,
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


logger = logging.getLogger(__name__)
RESULT_PREFIX = "OUTLOOKSYNC_RESULT="


def status_icon(color: str) -> QIcon:
    pixmap = QPixmap(32, 32)
    pixmap.fill(Qt.transparent)
    painter = QPainter(pixmap)
    painter.setRenderHint(QPainter.Antialiasing)
    painter.setBrush(QColor(color))
    painter.setPen(QColor("#ffffff"))
    painter.drawEllipse(3, 3, 26, 26)
    painter.end()
    return QIcon(pixmap)


class SettingsDialog(QDialog):
    def __init__(self, manager: ConfigManager, parent=None) -> None:
        super().__init__(parent)
        self.manager = manager
        self.config = manager.load()
        self.setWindowTitle("OutlookSync 设置")
        self.setMinimumWidth(520)
        layout = QFormLayout(self)

        self.profile = QLineEdit(self.config["outlook"].get("profile_name", ""))
        self.days_past = QSpinBox()
        self.days_past.setRange(0, 3650)
        self.days_past.setValue(int(self.config["outlook"]["sync_days_past"]))
        self.days_future = QSpinBox()
        self.days_future.setRange(1, 3650)
        self.days_future.setValue(int(self.config["outlook"]["sync_days_future"]))
        self.interval = QSpinBox()
        self.interval.setRange(1, 1440)
        self.interval.setValue(int(self.config["sync"]["interval_minutes"]))
        self.url = QLineEdit(self.config["target"].get("caldav_url", ""))
        self.username = QLineEdit(self.config["target"].get("username", ""))
        self.password = QLineEdit()
        self.password.setEchoMode(QLineEdit.Password)
        self.password.setPlaceholderText("留空表示不修改")
        self.calendar = QLineEdit(self.config["target"].get("calendar_name", ""))
        self.notifications = QCheckBox()
        self.notifications.setChecked(
            bool(self.config["desktop"].get("notifications", True))
        )
        self.startup = QCheckBox()
        self.startup.setChecked(
            bool(self.config["desktop"].get("start_with_windows", False))
        )

        layout.addRow("Outlook 配置文件", self.profile)
        layout.addRow("同步过去天数", self.days_past)
        layout.addRow("同步未来天数", self.days_future)
        layout.addRow("同步间隔（分钟）", self.interval)
        layout.addRow("CalDAV URL", self.url)
        layout.addRow("用户名", self.username)
        layout.addRow("应用密码", self.password)
        layout.addRow("目标日历", self.calendar)
        layout.addRow("桌面通知", self.notifications)
        layout.addRow("开机启动", self.startup)

        buttons = QDialogButtonBox(
            QDialogButtonBox.Save | QDialogButtonBox.Cancel
        )
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        layout.addRow(buttons)

    def accept(self) -> None:
        patch = {
            "outlook": {
                "profile_name": self.profile.text().strip(),
                "sync_days_past": self.days_past.value(),
                "sync_days_future": self.days_future.value(),
            },
            "target": {
                "caldav_url": self.url.text().strip(),
                "username": self.username.text().strip(),
                "calendar_name": self.calendar.text().strip(),
            },
            "sync": {"interval_minutes": self.interval.value()},
            "desktop": {
                "notifications": self.notifications.isChecked(),
                "start_with_windows": self.startup.isChecked(),
            },
        }
        password = self.password.text()
        if password:
            patch["target"]["password"] = password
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
    ) -> None:
        super().__init__()
        self.paths = paths
        self.config_manager = config_manager
        self.storage = storage
        self.mail_service = mail_service
        self.paused = False
        self.quitting = False
        self.next_sync = datetime.now()
        self.process: QProcess | None = None
        self.process_output = ""
        self.setWindowTitle("OutlookSync")
        self.resize(760, 520)

        tabs = QTabWidget()
        tabs.addTab(self._build_status_tab(), "状态")
        tabs.addTab(self._build_approval_tab(), "邮件审批")
        self.setCentralWidget(tabs)

        self.tray = QSystemTrayIcon(status_icon("#607d8b"), self)
        self.tray.setToolTip("OutlookSync 正在启动")
        menu = QMenu()
        menu.addAction("打开面板", self.show_window)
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

        actions = QHBoxLayout()
        sync_button = QPushButton("立即同步")
        sync_button.clicked.connect(self.start_sync)
        settings_button = QPushButton("设置")
        settings_button.clicked.connect(self.open_settings)
        logs_button = QPushButton("打开日志")
        logs_button.clicked.connect(self.open_logs)
        actions.addWidget(sync_button)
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
        self.tray.setToolTip(f"OutlookSync · {text}")

    def toggle_pause(self) -> None:
        self.paused = not self.paused
        self.pause_action.setText("恢复" if self.paused else "暂停")
        self.set_status("已暂停" if self.paused else "空闲", "#757575")
        if not self.paused:
            self.next_sync = datetime.now()

    def open_settings(self) -> None:
        if SettingsDialog(self.config_manager, self).exec() == QDialog.Accepted:
            self.next_sync = datetime.now()

    def open_logs(self) -> None:
        QDesktopServices.openUrl(QUrl.fromLocalFile(str(self.paths.log_dir)))

    def show_window(self) -> None:
        self.show()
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
    setup_logging(paths.log_dir)
    app = QApplication(sys.argv)
    app.setApplicationName("OutlookSync")
    app.setQuitOnLastWindowClosed(False)
    if not QSystemTrayIcon.isSystemTrayAvailable():
        QMessageBox.critical(None, "OutlookSync", "当前桌面不支持系统托盘。")
        return 1

    lock = QLockFile(str(paths.lock_file))
    lock.setStaleLockTime(30_000)
    if not lock.tryLock(100):
        QMessageBox.information(None, "OutlookSync", "OutlookSync 已经在运行。")
        return 0

    credentials = CredentialStore()
    config_manager = ConfigManager(paths, credentials)
    config = config_manager.load()
    storage = Storage(paths.database_file)
    worker = MailWorkerClient(config["outlook"].get("profile_name", ""))
    mail_service = MailService(
        worker,
        storage,
        paths,
        int(config["mail"].get("attachment_retention_hours", 24)),
    )
    api = LocalApiServer(
        mail_service.dispatch,
        credentials.get_or_create_api_token(),
        paths.runtime_file,
    )
    api.start()
    window = MainWindow(paths, config_manager, storage, mail_service)
    window.hide()
    window.set_status("空闲", "#607d8b")

    exit_code = app.exec()
    api.stop()
    worker.stop()
    lock.unlock()
    return exit_code
