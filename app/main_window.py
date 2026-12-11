import math
import os
from pathlib import Path
from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QDragEnterEvent, QDropEvent
from PySide6.QtWidgets import (
    QFileDialog,
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMainWindow,
    QMessageBox,
    QProgressBar,
    QPushButton,
    QSpinBox,
    QVBoxLayout,
    QWidget,
)

from app.pdf_worker import PdfSplitWorker, get_pdf_info


class DropZoneWidget(QFrame):
    """Khu vực hỗ trợ kéo thả hoặc nhấn để chọn file PDF."""

    file_dropped = Signal(str)
    clicked = Signal()

    def __init__(self):
        super().__init__()
        self.setAcceptDrops(True)
        self.setCursor(Qt.PointingHandCursor)
        self.setObjectName("DropZone")
        self.setProperty("dragOver", False)

        layout = QVBoxLayout(self)
        layout.setAlignment(Qt.AlignCenter)
        layout.setSpacing(6)

        self.title_label = QLabel("Kéo thả file PDF vào đây hoặc nhấn để chọn file")
        self.title_label.setObjectName("DropTitle")
        self.title_label.setAlignment(Qt.AlignCenter)

        self.subtitle_label = QLabel("Hỗ trợ file PDF dung lượng lớn • Giữ nguyên 100% chất lượng gốc")
        self.subtitle_label.setObjectName("DropSubtitle")
        self.subtitle_label.setAlignment(Qt.AlignCenter)

        layout.addWidget(self.title_label)
        layout.addWidget(self.subtitle_label)

    def _set_drag_style(self, active: bool):
        self.setProperty("dragOver", active)
        self.style().unpolish(self)
        self.style().polish(self)

    def dragEnterEvent(self, event: QDragEnterEvent):
        if event.mimeData().hasUrls():
            urls = event.mimeData().urls()
            if len(urls) == 1 and urls[0].toLocalFile().lower().endswith(".pdf"):
                event.acceptProposedAction()
                self._set_drag_style(True)
                return
        event.ignore()

    def dragLeaveEvent(self, event):
        self._set_drag_style(False)
        super().dragLeaveEvent(event)

    def dropEvent(self, event: QDropEvent):
        self._set_drag_style(False)
        urls = event.mimeData().urls()
        if urls:
            local_path = urls[0].toLocalFile()
            if local_path.lower().endswith(".pdf"):
                self.file_dropped.emit(local_path)
                event.acceptProposedAction()
                return
        event.ignore()

    def mousePressEvent(self, event):
        if event.button() == Qt.LeftButton:
            self.clicked.emit()
        super().mousePressEvent(event)


class MainWindow(QMainWindow):
    """Cửa sổ chính của ứng dụng PDF Splitter."""

    def __init__(self):
        super().__init__()
        self.setWindowTitle("PDF Splitter")
        self.setMinimumSize(640, 520)
        self.resize(680, 560)

        self.current_pdf_info: dict | None = None
        self.worker: PdfSplitWorker | None = None

        self._setup_ui()
        self._apply_styles()

    def _setup_ui(self):
        central_widget = QWidget()
        self.setCentralWidget(central_widget)

        root_layout = QVBoxLayout(central_widget)
        root_layout.setContentsMargins(24, 24, 24, 24)
        root_layout.setSpacing(16)

        # Tiêu đề ứng dụng
        header_label = QLabel("PDF Splitter")
        header_label.setObjectName("AppHeader")
        root_layout.addWidget(header_label)

        # 1. Khu vực chọn / kéo thả file
        self.drop_zone = DropZoneWidget()
        self.drop_zone.setMinimumHeight(110)
        self.drop_zone.file_dropped.connect(self.load_pdf_file)
        self.drop_zone.clicked.connect(self.browse_pdf_file)
        root_layout.addWidget(self.drop_zone)

        # 2. Khung hiển thị thông tin file PDF
        info_card = QFrame()
        info_card.setObjectName("Card")
        info_layout = QGridLayout(info_card)
        info_layout.setContentsMargins(16, 14, 16, 14)
        info_layout.setHorizontalSpacing(16)
        info_layout.setVerticalSpacing(8)

        info_layout.addWidget(self._make_key_label("Tên file:"), 0, 0)
        self.file_name_value = QLabel("Chưa chọn file")
        self.file_name_value.setObjectName("ValueLabel")
        self.file_name_value.setWordWrap(True)
        info_layout.addWidget(self.file_name_value, 0, 1)

        info_layout.addWidget(self._make_key_label("Dung lượng:"), 1, 0)
        self.file_size_value = QLabel("—")
        self.file_size_value.setObjectName("ValueLabel")
        info_layout.addWidget(self.file_size_value, 1, 1)

        info_layout.addWidget(self._make_key_label("Tổng số trang:"), 2, 0)
        self.total_pages_value = QLabel("—")
        self.total_pages_value.setObjectName("ValueLabel")
        info_layout.addWidget(self.total_pages_value, 2, 1)

        info_layout.setColumnStretch(1, 1)
        root_layout.addWidget(info_card)

        # 3. Khung cấu hình chia file & thư mục lưu
        config_card = QFrame()
        config_card.setObjectName("Card")
        config_layout = QGridLayout(config_card)
        config_layout.setContentsMargins(16, 14, 16, 14)
        config_layout.setHorizontalSpacing(12)
        config_layout.setVerticalSpacing(12)

        config_layout.addWidget(self._make_key_label("Số trang mỗi file:"), 0, 0)

        pages_row = QHBoxLayout()
        pages_row.setSpacing(12)

        self.pages_spinbox = QSpinBox()
        self.pages_spinbox.setRange(1, 100000)
        self.pages_spinbox.setValue(200)
        self.pages_spinbox.setSuffix(" trang")
        self.pages_spinbox.setMinimumWidth(140)
        self.pages_spinbox.valueChanged.connect(self._update_estimate_label)

        self.estimate_label = QLabel("")
        self.estimate_label.setObjectName("HintLabel")

        pages_row.addWidget(self.pages_spinbox)
        pages_row.addWidget(self.estimate_label)
        pages_row.addStretch()
        config_layout.addLayout(pages_row, 0, 1)

        config_layout.addWidget(self._make_key_label("Thư mục lưu:"), 1, 0)

        dir_row = QHBoxLayout()
        dir_row.setSpacing(8)

        self.output_dir_input = QLineEdit()
        self.output_dir_input.setPlaceholderText("Chọn thư mục lưu các file PDF sau khi chia...")
        self.output_dir_input.setReadOnly(True)

        self.browse_dir_btn = QPushButton("Chọn thư mục")
        self.browse_dir_btn.setObjectName("SecondaryButton")
        self.browse_dir_btn.setCursor(Qt.PointingHandCursor)
        self.browse_dir_btn.clicked.connect(self.browse_output_directory)

        dir_row.addWidget(self.output_dir_input)
        dir_row.addWidget(self.browse_dir_btn)
        config_layout.addLayout(dir_row, 1, 1)

        config_layout.setColumnStretch(1, 1)
        root_layout.addWidget(config_card)

        # 4. Thanh tiến trình & trạng thái
        progress_layout = QVBoxLayout()
        progress_layout.setSpacing(6)

        self.status_label = QLabel("Sẵn sàng.")
        self.status_label.setObjectName("HintLabel")

        self.progress_bar = QProgressBar()
        self.progress_bar.setRange(0, 100)
        self.progress_bar.setValue(0)
        self.progress_bar.setTextVisible(True)
        self.progress_bar.setFixedHeight(22)

        progress_layout.addWidget(self.status_label)
        progress_layout.addWidget(self.progress_bar)
        root_layout.addLayout(progress_layout)

        root_layout.addStretch()

        # 5. Nút thực thi
        action_layout = QHBoxLayout()
        action_layout.addStretch()

        self.split_btn = QPushButton("Bắt đầu chia PDF")
        self.split_btn.setObjectName("PrimaryButton")
        self.split_btn.setCursor(Qt.PointingHandCursor)
        self.split_btn.setEnabled(False)
        self.split_btn.setMinimumSize(180, 40)
        self.split_btn.clicked.connect(self.start_splitting)

        action_layout.addWidget(self.split_btn)
        root_layout.addLayout(action_layout)

    @staticmethod
    def _make_key_label(text: str) -> QLabel:
        label = QLabel(text)
        label.setObjectName("KeyLabel")
        return label

    def _apply_styles(self):
        self.setStyleSheet("""
            QMainWindow, QWidget {
                background-color: #F5F7FA;
                color: #1E293B;
                font-family: "Segoe UI", sans-serif;
                font-size: 13px;
            }
            QLabel#AppHeader {
                font-size: 20px;
                font-weight: 700;
                color: #0F172A;
            }
            QFrame#DropZone {
                background-color: #FFFFFF;
                border: 2px dashed #94A3B8;
                border-radius: 10px;
            }
            QFrame#DropZone:hover, QFrame#DropZone[dragOver="true"] {
                background-color: #EFF6FF;
                border-color: #2563EB;
            }
            QLabel#DropTitle {
                font-size: 14px;
                font-weight: 600;
                color: #1D4ED8;
                background: transparent;
            }
            QLabel#DropSubtitle {
                font-size: 12px;
                color: #64748B;
                background: transparent;
            }
            QFrame#Card {
                background-color: #FFFFFF;
                border: 1px solid #E2E8F0;
                border-radius: 10px;
            }
            QLabel#KeyLabel {
                color: #64748B;
                font-weight: 500;
                background: transparent;
            }
            QLabel#ValueLabel {
                color: #0F172A;
                font-weight: 600;
                background: transparent;
            }
            QLabel#HintLabel {
                color: #475569;
                font-size: 12px;
                background: transparent;
            }
            QSpinBox, QLineEdit {
                background-color: #F8FAFC;
                border: 1px solid #CBD5E1;
                border-radius: 6px;
                padding: 6px 10px;
                color: #0F172A;
            }
            QSpinBox:focus, QLineEdit:focus {
                border-color: #2563EB;
                background-color: #FFFFFF;
            }
            QPushButton#PrimaryButton {
                background-color: #2563EB;
                color: #FFFFFF;
                font-weight: 600;
                border: none;
                border-radius: 8px;
                padding: 8px 20px;
            }
            QPushButton#PrimaryButton:hover {
                background-color: #1D4ED8;
            }
            QPushButton#PrimaryButton:disabled {
                background-color: #94A3B8;
            }
            QPushButton#SecondaryButton {
                background-color: #FFFFFF;
                color: #1E293B;
                border: 1px solid #CBD5E1;
                border-radius: 6px;
                padding: 6px 14px;
                font-weight: 500;
            }
            QPushButton#SecondaryButton:hover {
                background-color: #F1F5F9;
            }
            QProgressBar {
                background-color: #E2E8F0;
                border: none;
                border-radius: 6px;
                text-align: center;
                font-weight: 600;
                color: #0F172A;
            }
            QProgressBar::chunk {
                background-color: #2563EB;
                border-radius: 6px;
            }
        """)

    def browse_pdf_file(self):
        file_path, _ = QFileDialog.getOpenFileName(
            self,
            "Chọn file PDF cần chia",
            "",
            "PDF Files (*.pdf)",
        )
        if file_path:
            self.load_pdf_file(file_path)

    def load_pdf_file(self, file_path: str):
        try:
            self.status_label.setText("Đang đọc thông tin file PDF...")
            info = get_pdf_info(file_path)
            self.current_pdf_info = info

            self.file_name_value.setText(info["name"])
            self.file_size_value.setText(info["size_str"])
            self.total_pages_value.setText(f"{info['total_pages']:,} trang")

            # Cập nhật giới hạn spinbox theo tổng số trang
            self.pages_spinbox.setMaximum(info["total_pages"])
            if self.pages_spinbox.value() > info["total_pages"]:
                self.pages_spinbox.setValue(info["total_pages"])

            # Tự động gợi ý thư mục lưu mặc định cùng thư mục với file gốc nếu chưa chọn
            if not self.output_dir_input.text().strip():
                default_out_dir = str(Path(info["path"]).parent)
                self.output_dir_input.setText(default_out_dir)

            self._update_estimate_label()
            self.progress_bar.setValue(0)
            self.status_label.setText("Đã tải file thành công. Sẵn sàng chia.")
            self.split_btn.setEnabled(True)

        except Exception as exc:
            self.current_pdf_info = None
            self.split_btn.setEnabled(False)
            self.status_label.setText("Lỗi khi đọc file PDF.")
            QMessageBox.critical(self, "Không thể mở file PDF", str(exc))

    def browse_output_directory(self):
        start_dir = self.output_dir_input.text().strip() or ""
        directory = QFileDialog.getExistingDirectory(
            self,
            "Chọn thư mục lưu kết quả",
            start_dir,
        )
        if directory:
            self.output_dir_input.setText(directory)

    def _update_estimate_label(self):
        if not self.current_pdf_info:
            self.estimate_label.setText("")
            return
        total_pages = self.current_pdf_info["total_pages"]
        per_file = self.pages_spinbox.value()
        num_files = math.ceil(total_pages / per_file)
        self.estimate_label.setText(f"→ Sẽ tạo ra {num_files} file PDF")

    def _set_controls_enabled(self, enabled: bool):
        self.drop_zone.setEnabled(enabled)
        self.pages_spinbox.setEnabled(enabled)
        self.browse_dir_btn.setEnabled(enabled)
        self.split_btn.setEnabled(enabled)

    def start_splitting(self):
        if not self.current_pdf_info:
            QMessageBox.warning(self, "Thiếu thông tin", "Vui lòng chọn file PDF trước.")
            return

        output_dir = self.output_dir_input.text().strip()
        if not output_dir:
            QMessageBox.warning(self, "Thiếu thông tin", "Vui lòng chọn thư mục lưu kết quả.")
            return

        pages_per_file = self.pages_spinbox.value()

        self._set_controls_enabled(False)
        self.progress_bar.setValue(0)

        self.worker = PdfSplitWorker(
            source_path=self.current_pdf_info["path"],
            output_dir=output_dir,
            pages_per_file=pages_per_file,
        )
        self.worker.progress_changed.connect(self._on_progress_changed)
        self.worker.finished_success.connect(self._on_split_finished)
        self.worker.error_occurred.connect(self._on_split_error)
        self.worker.start()

    def _on_progress_changed(self, percent: int, message: str):
        self.progress_bar.setValue(percent)
        self.status_label.setText(message)

    def _on_split_finished(self, summary: dict):
        self._set_controls_enabled(True)
        self.progress_bar.setValue(100)
        self.status_label.setText(
            f"Hoàn tất! Đã tạo {summary['total_files']} file ({summary['verified_total_pages']:,} trang đã kiểm tra)."
        )

        msg = QMessageBox(self)
        msg.setIcon(QMessageBox.Information)
        msg.setWindowTitle("Chia PDF hoàn tất")
        msg.setText("Quá trình chia và đối soát số trang đã hoàn tất thành công!")
        msg.setInformativeText(
            f"• Tổng số file tạo ra: {summary['total_files']} file\n"
            f"• Tổng số trang kiểm tra: {summary['verified_total_pages']:,} / {summary['total_source_pages']:,} trang\n"
            f"• Thư mục lưu: {summary['output_dir']}"
        )
        open_folder_btn = msg.addButton("Mở thư mục lưu", QMessageBox.ActionRole)
        msg.addButton("Đóng", QMessageBox.AcceptRole)
        msg.exec()

        if msg.clickedButton() == open_folder_btn:
            os.startfile(summary["output_dir"])

    def _on_split_error(self, error_message: str):
        self._set_controls_enabled(True)
        self.status_label.setText("Xử lý thất bại.")
        QMessageBox.critical(self, "Lỗi xử lý PDF", error_message)