import math
import os
from pathlib import Path
from PySide6.QtCore import QThread, Signal
from pypdf import PdfReader, PdfWriter


def format_file_size(size_bytes: int) -> str:
    """Chuyển đổi dung lượng byte sang định dạng dễ đọc (KB, MB, GB)."""
    if size_bytes <= 0:
        return "0 B"
    units = ("B", "KB", "MB", "GB", "TB")
    index = min(int(math.log(size_bytes, 1024)), len(units) - 1)
    value = size_bytes / (1024 ** index)
    return f"{value:.2f} {units[index]}"


def get_pdf_info(file_path: str) -> dict:
    """Đọc thông tin cơ bản của file PDF (tên, dung lượng, tổng số trang)."""
    path = Path(file_path)
    if not path.is_file():
        raise FileNotFoundError("Không tìm thấy file PDF.")

    size_bytes = path.stat().st_size
    reader = PdfReader(str(path))
    if reader.is_encrypted:
        raise ValueError("File PDF đang được đặt mật khẩu bảo vệ. Vui lòng mở khóa trước khi chia.")

    total_pages = len(reader.pages)
    if total_pages == 0:
        raise ValueError("File PDF rỗng (0 trang).")

    return {
        "name": path.name,
        "path": str(path.resolve()),
        "size_bytes": size_bytes,
        "size_str": format_file_size(size_bytes),
        "total_pages": total_pages,
    }


def _build_safe_output_path(output_dir: Path, base_name: str, part_index: int, pad_width: int) -> Path:
    """Tạo đường dẫn file đầu ra có đánh số thứ tự rõ ràng và chống ghi đè."""
    part_label = str(part_index).zfill(pad_width)
    candidate = output_dir / f"{base_name}_part_{part_label}.pdf"
    counter = 1
    while candidate.exists():
        candidate = output_dir / f"{base_name}_part_{part_label} ({counter}).pdf"
        counter += 1
    return candidate


class PdfSplitWorker(QThread):
    """Luồng chạy nền thực hiện chia PDF và đối soát số trang đầu ra."""

    progress_changed = Signal(int, str)      # (phần trăm 0-100, thông báo trạng thái)
    finished_success = Signal(dict)          # Trả về báo cáo kết quả khi hoàn tất
    error_occurred = Signal(str)             # Trả về thông báo lỗi nếu thất bại

    def __init__(self, source_path: str, output_dir: str, pages_per_file: int):
        super().__init__()
        self.source_path = Path(source_path).resolve()
        self.output_dir = Path(output_dir).resolve()
        self.pages_per_file = pages_per_file
        self._is_cancelled = False

    def cancel(self):
        self._is_cancelled = True

    def run(self):
        try:
            if not self.source_path.is_file():
                self.error_occurred.emit("File PDF nguồn không tồn tại.")
                return

            if self.pages_per_file <= 0:
                self.error_occurred.emit("Số trang mỗi file phải lớn hơn 0.")
                return

            self.output_dir.mkdir(parents=True, exist_ok=True)

            self.progress_changed.emit(0, "Đang đọc cấu trúc file PDF gốc...")
            reader = PdfReader(str(self.source_path))
            total_pages = len(reader.pages)

            if total_pages == 0:
                self.error_occurred.emit("File PDF không có trang nào để chia.")
                return

            total_parts = math.ceil(total_pages / self.pages_per_file)
            pad_width = max(3, len(str(total_parts)))
            base_name = self.source_path.stem

            created_files = []
            verified_total_pages = 0

            for part_idx in range(total_parts):
                if self._is_cancelled:
                    self.error_occurred.emit("Đã hủy tiến trình chia file.")
                    return

                start_page = part_idx * self.pages_per_file
                end_page = min(start_page + self.pages_per_file, total_pages)
                expected_count = end_page - start_page

                writer = PdfWriter()
                for page_num in range(start_page, end_page):
                    # Sao chép trực tiếp đối tượng trang gốc, không render/nén lại
                    writer.add_page(reader.pages[page_num])

                out_path = _build_safe_output_path(
                    self.output_dir, base_name, part_idx + 1, pad_width
                )

                # Bảo vệ tuyệt đối không bao giờ ghi đè lên file gốc
                if out_path.resolve() == self.source_path:
                    self.error_occurred.emit("Lỗi an toàn: Đường dẫn xuất trùng với file gốc.")
                    return

                with open(out_path, "wb") as out_file:
                    writer.write(out_file)

                # Kiểm tra đối soát số trang thực tế của file vừa xuất
                verify_reader = PdfReader(str(out_path))
                actual_count = len(verify_reader.pages)
                if actual_count != expected_count:
                    self.error_occurred.emit(
                        f"Lỗi đối soát tại file {out_path.name}: "
                        f"kỳ vọng {expected_count} trang nhưng thực tế có {actual_count} trang."
                    )
                    return

                verified_total_pages += actual_count
                created_files.append({
                    "name": out_path.name,
                    "path": str(out_path),
                    "pages": actual_count,
                    "range": f"{start_page + 1}-{end_page}",
                })

                percent = int(((part_idx + 1) / total_parts) * 100)
                self.progress_changed.emit(
                    percent,
                    f"Đã xử lý & kiểm tra phần {part_idx + 1}/{total_parts} ({out_path.name})",
                )

            # Đối soát tổng số trang cuối cùng
            if verified_total_pages != total_pages:
                self.error_occurred.emit(
                    f"Lỗi toàn vẹn dữ liệu: Tổng số trang đầu ra ({verified_total_pages}) "
                    f"không khớp với file gốc ({total_pages})."
                )
                return

            self.finished_success.emit({
                "total_source_pages": total_pages,
                "verified_total_pages": verified_total_pages,
                "total_files": len(created_files),
                "output_dir": str(self.output_dir),
                "files": created_files,
            })

        except Exception as exc:
            self.error_occurred.emit(f"Đã xảy ra lỗi trong quá trình xử lý: {exc}")