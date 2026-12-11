import sys
from pathlib import Path
from PySide6.QtGui import QIcon
from PySide6.QtWidgets import QApplication
from app.main_window import MainWindow


def get_resource_path(relative_path: str) -> Path:
    """Lấy đường dẫn tài nguyên tương thích cả khi chạy script lẫn đóng gói PyInstaller."""
    base_path = getattr(sys, "_MEIPASS", Path(__file__).resolve().parent)
    return Path(base_path) / relative_path


def main():
    app = QApplication(sys.argv)
    app.setApplicationName("PDF Splitter")

    icon_path = get_resource_path("assets/icon.ico")
    if icon_path.is_file():
        app.setWindowIcon(QIcon(str(icon_path)))

    window = MainWindow()
    window.show()
    sys.exit(app.exec())


if __name__ == "__main__":
    main()