# Kế hoạch: Độ tin cậy, hiệu năng và trải nghiệm người dùng

**Mục tiêu:** Không bao giờ làm mất nội dung của người viết một cách âm thầm; biên dịch nhanh với tài liệu lớn; lỗi và cảnh báo dễ hiểu.

**Ràng buộc:** Giữ nguyên quy chuẩn trình bày ĐATN (lề, cỡ chữ, đánh số, bìa) và cú pháp Markdown đang dùng.

## Hiện trạng đã tái hiện được

| # | Nhóm | Vấn đề | Nguyên nhân gốc |
| :-- | :-- | :-- | :-- |
| 1 | Mất nội dung | Khối code, tiêu đề `####`, ảnh thứ 2 trong đoạn, chữ nằm cạnh ảnh biến mất | Vòng lặp Pass 2 bỏ qua token lạ, mỗi đoạn chỉ nhớ 1 ảnh |
| 2 | Mất nội dung | Danh sách mất dấu đầu dòng / số thứ tự | Token danh sách không được xử lý |
| 3 | Mất nội dung | `giá $5 và $10` thành `giá 10`; `<!-- -->` và `$$` trong khối code bị xử lý nhầm | Tiền xử lý bằng regex trên toàn văn bản |
| 4 | Sai định dạng | `_nghiêng_`, `__đậm__`, `***cả hai***`, `~~gạch~~`, `\*` in ra nguyên văn; code nội dòng mất font | Tự tách inline bằng regex thay vì dùng markdown-it |
| 5 | Sai số liệu | Trích dẫn trong tiêu đề, chú thích và bảng HTML không được đánh số; BibTeX dạng `year = 2020` hoặc `{A {B} C}` đọc sai | Chỉ quét token `inline`; parser BibTeX bằng regex |
| 6 | Sai số liệu | `PHỤ LỤC CẤU HÌNH` bị hiểu là "Phụ lục C"; `10_x.md` đứng trước `2_x.md` | Regex thiếu ranh giới từ; sắp xếp theo chuỗi |
| 7 | PDF | Mục lục bị chèn vào giữa câu có chữ "mục lục"; trang trắng sau Mục lục; công thức biến mất khi thiếu `libreoffice-math` mà không báo | Tìm vị trí bằng tìm kiếm văn bản; ngắt trang bằng đoạn rỗng |
| 8 | DOCX | XML sai thứ tự schema (21 lỗi ở bản mẫu), Word có thể đòi "sửa chữa" tệp | Dùng `append` thay vì chèn đúng vị trí |
| 9 | Bìa | Tên đề tài dài đẩy dòng "Hà Nội – 2026" sang trang riêng | Ước lượng chiều cao không tính xuống dòng |
| 10 | Hiệu năng | Tài liệu 10 bảng × 100 hàng mất gần 2 phút (có profiler) | `table.cell()` của python-docx là O(n²) |
| 11 | Trải nghiệm | Máy không có LibreOffice thì `build.sh` thoát với lỗi; venv cài dở thì hỏng vĩnh viễn; sai đường dẫn thì in traceback; tham chiếu / ảnh sai không cảnh báo | Thiếu xử lý lỗi |
| 12 | Mất nội dung | **Nghiêm trọng nhất:** bước xuất PDF ghi đè DOCX, máy thiếu `libreoffice-math` thì mọi công thức trong DOCX bị xóa | LibreOffice lưu thẳng lên tệp của người dùng |
| 13 | Tài liệu | Cú pháp `<!--TABLE_CAPTION-->`, `<!--MATH_BLOCK-->` trong README không hoạt động | Bộ lọc comment xóa trước khi nhận diện |

## Kiến trúc

`văn bản → parser (markdown-it + luật riêng) → blocks (cây khối) → Pass 1: indexer → Pass 2: docx_builder`

- `parser.py`: lọc comment có nhận biết code; luật markdown-it cho `$…$`, `$$…$$ {#eq:id}`, `: chú thích {#tbl:id}`.
- `blocks.py` (mới): chuyển token thành cây khối; mọi loại khối đều có đích đến, không còn nhánh "bỏ qua".
- `bibtex.py` (mới): parser BibTeX theo ngoặc cân bằng.
- `docx_builder.py`: một đường dựng bảng duy nhất cho Markdown và HTML, tạo XML trực tiếp (O(n)); danh sách dùng numbering thật của Word.
- `pdf_converter.py`: làm việc trên bản sao, chỉ thay DOCX gốc khi còn đủ công thức; cập nhật Mục lục qua trường TOC; hồ sơ LibreOffice riêng; cảnh báo khi thiếu bộ phận Math.

## Các bước

1. [x] Viết kiểm thử hành vi đầu-cuối, xác nhận thất bại trên mã cũ.
2. [x] `parser.py`, `blocks.py`, `bibtex.py`.
3. [x] `indexer.py`: các sửa lỗi 5, 6 và gom cảnh báo.
4. [x] `docx_builder.py`, `section_manager.py`, `cover_generator.py`: lỗi 1–4, 7–10.
5. [x] `cli.py`, `pdf_converter.py`, `build.sh`: lỗi 7, 11.
6. [x] So sánh bản in trước/sau của hai template, kiểm tra schema, đo hiệu năng.
7. [x] Cập nhật README.
8. [x] Hai lượt đánh giá độc lập (dùng thử như người viết, đọc mã), sửa các lỗi tìm được kèm kiểm thử.
