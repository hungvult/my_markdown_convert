# md2docx: Bộ biên dịch Markdown sang DOCX & PDF chuẩn Đồ án Tốt nghiệp

Công cụ tự động hóa quá trình chuyển đổi tài liệu từ Markdown sang định dạng Microsoft Word (.docx) và PDF, tuân thủ 100% quy chuẩn trình bày Báo cáo Đồ án Tốt nghiệp (ĐATN) của Trường Đại học Giao thông Vận tải.

Hệ thống được thiết kế phục vụ quy trình cộng tác viết tài liệu giữa người dùng và Trí tuệ Nhân tạo (AI), hỗ trợ tính toán tĩnh (static resolution) số hiệu phân cấp và loại bỏ toàn bộ comment chỉ dẫn khi xuất bản.

---

## 1. Cấu trúc thư mục chuẩn hóa

Dự án được phân tách theo nguyên lý **Separation of Concerns**: mã nguồn công cụ, các mẫu giải pháp (templates) và thư mục xuất bản (out/) hoàn toàn độc lập:

```
my_markdown_convert/
├── md2docx/                      # Mã nguồn công cụ lõi
│   ├── config.py                 # Cấu hình lề A4, font Times New Roman, khoảng cách đoạn
│   ├── parser.py                 # Lọc comment HTML đa tầng, luật markdown-it cho công thức & chú thích bảng
│   ├── blocks.py                 # Chuyển token Markdown thành cây khối (đoạn, danh sách, bảng, hình, code...)
│   ├── bibtex.py                 # Trình đọc tệp BibTeX
│   ├── indexer.py                # Đánh số phân cấp tĩnh 2-pass và resolve tham chiếu chéo
│   ├── cover_generator.py        # Sinh Trang bìa & Phụ bìa chuẩn Phụ lục 1 (khung viền đôi)
│   ├── section_manager.py        # Quản lý 3 Section OOXML (Bìa, Front Matter, Body có Header)
│   ├── docx_builder.py           # Dựng tài liệu DOCX, bảng biểu, hình ảnh, công thức
│   ├── pdf_converter.py          # Cập nhật Mục lục và xuất PDF qua LibreOffice
│   ├── cli.py                    # Giao diện dòng lệnh CLI (tự động nhận diện project root)
│   └── assets/                   # Tài nguyên dự phòng của engine
│       └── logo.jpg              # Logo trường chuẩn
│
├── templates/                    # Hai dạng giải pháp độc lập (Self-contained)
│   ├── single_file/              # Giải pháp 1: File đơn lẻ (Tất cả trong 1 file)
│   │   ├── content.md            # Toàn bộ nội dung và Metadata (YAML Frontmatter) trong 1 file
│   │   ├── references.bib        # Cơ sở dữ liệu tài liệu tham khảo BibTeX
│   │   └── assets/               # Hình ảnh, sơ đồ cục bộ
│   │       └── logo.jpg
│   │
│   └── multi_chapter/            # Giải pháp 2: Đa chương (Khuyến nghị cho AI)
│       ├── chapters/             # 00_loi_cam_on.md đến 06_tai_lieu_tham_khao.md
│       ├── thesis.yaml           # Metadata riêng
│       ├── references.bib        # Cơ sở dữ liệu BibTeX riêng
│       └── assets/               # Hình ảnh, sơ đồ cục bộ
│           └── logo.jpg
│
├── tests/                        # Kiểm thử tự động (pytest)
│
├── out/                          # Thư mục chứa sản phẩm đầu ra (Được gitignore)
│   ├── single_file/
│   │   └── output.docx           # Kèm output.pdf nếu thêm --pdf
│   └── multi_chapter/
│       └── output.docx
│
├── build.sh                      # Script biên dịch tự động 1 lệnh (Linux / macOS)
├── build.bat                     # Script tương đương cho Windows, chỉ tạo DOCX
├── requirements.txt              # Danh sách thư viện phụ thuộc
├── requirements-dev.txt          # Thêm thư viện để chạy kiểm thử
└── README.md                     # Tài liệu hướng dẫn sử dụng
```

---

## 2. Cài đặt và Môi trường

Chỉ cần Python 3.10+ để tạo file DOCX. Script tự tạo môi trường ảo và cài thư viện trong lần chạy đầu:

```bash
./build.sh single        # Linux / macOS
```

```bat
build.bat single
```

(trên Windows; nếu dùng PowerShell thì gõ `.\build.bat single`)

Hoặc cài đặt thủ công:

```bash
python3 -m venv .venv
./.venv/bin/pip install -r requirements.txt
```

**Chỉ khi muốn xuất PDF tự động** (`--pdf`) mới cần thêm LibreOffice. Trên Ubuntu/Debian:

```bash
sudo apt install libreoffice-writer libreoffice-math python3-uno
```

> **Quan trọng**: Thiếu `libreoffice-math` thì mọi công thức trong PDF sẽ bị trống. Công cụ sẽ cảnh báo khi gặp trường hợp này và giữ nguyên công thức trong file DOCX.

Chạy kiểm thử sau khi sửa mã nguồn:

```bash
./.venv/bin/pip install -r requirements-dev.txt
./.venv/bin/python -m pytest
```

---

## 3. Hướng dẫn sử dụng

### 3.1. Các lệnh biên dịch nhanh

Mặc định chỉ tạo file DOCX. Trên Windows, thay `./build.sh` bằng `build.bat`:

```bash
# 1. Biên dịch giải pháp File đơn (single_file):
./build.sh single

# 2. Biên dịch giải pháp Đa chương (multi_chapter):
./build.sh multi

# 3. Biên dịch cả 2 giải pháp:
./build.sh all

# 4. Biên dịch tài liệu của riêng bạn (file .md hoặc thư mục):
./build.sh my_doc/ out/my_doc.docx

# 5. Dọn dẹp toàn bộ file sinh ra trong out/:
./build.sh clean

# 6. Xem hướng dẫn:
./build.sh --help

# 7. Xuất kèm PDF qua LibreOffice (chỉ build.sh, dùng được với mọi lệnh biên dịch ở trên):
./build.sh single --pdf
```

### 3.2. Hoàn thiện số trang và xuất PDF bằng Word

Số chương, hình, bảng, công thức và trích dẫn đã được ghi sẵn trong file. Riêng **số trang** trong Mục lục, Danh mục hình và Danh mục bảng chỉ có sau khi Word dàn trang:

1. Mở file DOCX, chọn **Yes** khi Word hỏi cập nhật trường (update fields).
2. Nếu Word không hỏi: nhấn **Ctrl+A** rồi **F9**, chọn *Update entire table* nếu được hỏi.
3. Lưu file. Cần PDF thì chọn **File > Save As > PDF**.

### 3.3. Chạy trực tiếp qua CLI Python

```bash
# Biên dịch thư mục bất kỳ và chỉ định file xuất ra
python -m md2docx.cli build templates/single_file -o out/single_file/output.docx
python -m md2docx.cli build templates/multi_chapter -o out/multi_chapter/output.docx

# Tùy biến chỉ định config và bib riêng biệt
python -m md2docx.cli build my_doc/ -o out/custom.docx -c my_doc/thesis.yaml -b my_doc/refs.bib

# Thêm --pdf để cập nhật Mục lục và xuất PDF (cần LibreOffice)
python -m md2docx.cli build my_doc/ -o out/custom.docx --pdf
```

Các tệp chương được ghép theo thứ tự số tự nhiên (`2_xxx.md` đứng trước `10_xxx.md`); `README.md` được bỏ qua.

### 3.4. Tùy chọn trình bày

Khai báo trong `thesis.yaml` hoặc YAML Frontmatter; bỏ trống thì dùng giá trị mặc định:

| Khóa | Mặc định | Ý nghĩa |
| :--- | :--- | :--- |
| `phu_bia` | `true` | `false` để bỏ trang phụ bìa |
| `toc_depth` | `3` | Số cấp tiêu đề đưa vào Mục lục, từ 1 đến 6 |
| `chu_thich_bang` | `tren` | `duoi` để đặt chú thích phía dưới bảng |

### 3.5. Đọc cảnh báo khi biên dịch

Công cụ không dừng lại vì lỗi nhỏ mà in dòng `[CẢNH BÁO]` để bạn sửa. Nên xử lý hết cảnh báo trước khi nộp bài:

| Cảnh báo | Cách xử lý |
| :--- | :--- |
| Tham chiếu `@...` không giải được | Sai chính tả nhãn, hoặc thiếu khóa trong `references.bib` |
| Nhãn bị trùng | Hai hình / bảng / công thức dùng chung một `{#id}` |
| Không tìm thấy / không đọc được ảnh | Kiểm tra đường dẫn; Word không nhận SVG và WebP, hãy đổi sang PNG |
| Không chuyển được công thức | LaTeX sai cú pháp; mã LaTeX được giữ nguyên trong bài |
| Comment HTML thiếu dấu đóng `-->` | Toàn bộ nội dung phía sau trong tệp bị bỏ qua, cần đóng comment |
| Trang bìa đang dùng thông tin mẫu | Khai báo `de_tai`, `thong_tin` trong `thesis.yaml` hoặc frontmatter |

---

## 4. Quy ước cú pháp Markdown (Dành cho Người viết & AI)

### 4.1. Tiêu đề phân cấp (Headings)

- `# TÊN TIÊU ĐỀ`: Heading 1. Tự động ngắt trang, căn giữa, in đậm 18pt.
  - Các tiêu đề Front Matter (`LỜI CẢM ƠN`, `LỜI CAM ĐOAN`, `MỤC LỤC`, `DANH MỤC...`) nằm ở Section 2.
  - Các tiêu đề Chương tự động được gán tiền tố `CHƯƠNG X.` và chuyển sang Section 3.
- `## Tên mục`: Heading 2. Tự động đánh số `X.Y.` (ví dụ: `1.1.`), căn trái, in đậm 16pt.
- `### Tên tiểu mục`: Heading 3. Tự động đánh số `X.Y.Z.` (ví dụ: `1.1.1.`), căn trái, in đậm 14pt.
- `#### Tên ý`: Không đánh số, in đậm nghiêng 13pt, chỉ vào Mục lục khi `toc_depth` từ 4 trở lên.
- Thêm `{-}` để không đánh số, `{.notoc}` để không đưa vào Mục lục (vẫn đánh số): `## Ghi chú {.notoc}`.
- Số tự gõ ở đầu mục (`## 1.2. Tên`, `## 3. Tên`) được thay bằng số tự động.
- Tài liệu ngắn không có `# Chương`: `##` được đánh số `1.`, `###` được đánh số `1.1.` và Mục lục bắt đầu từ `##`.

### 4.2. Hình ảnh (Figures)

Cú pháp đặt trong văn bản:

```markdown
![Sơ đồ kiến trúc tổng quan của hệ thống](assets/architecture.png){#fig:arch}
```

- Ảnh được căn giữa trang, rộng 14.5cm và không cao quá một trang.
- Tùy chỉnh độ rộng: `{#fig:arch width=8cm}` hoặc `{#fig:arch width=60%}` (phần trăm bề rộng vùng chữ).
- Tiêu đề tự động đặt **PHÍA DƯỚI** ảnh theo định dạng:
  `Hình X.Y. Sơ đồ kiến trúc tổng quan của hệ thống`.

### 4.3. Bảng biểu (Tables)

Đặt dòng chú thích bắt đầu bằng dấu hai chấm ngay trước (hoặc ngay sau) bảng:

```markdown
: Bảng thông tin tài khoản người dùng {#tbl:users}

| Tên trường | Kiểu dữ liệu | Mô tả |
| :--- | :--- | :--- |
| id | BIGINT | Khóa chính |
| username | VARCHAR(50) | Tên đăng nhập |
```

- Tiêu đề tự động đặt **PHÍA TRÊN** bảng (hoặc phía dưới nếu khai báo `chu_thich_bang: duoi`) theo định dạng:
  `Bảng X.Y. Bảng thông tin tài khoản người dùng`.
- Các bảng không gắn chú thích (như Bảng danh mục từ viết tắt) sẽ không bị đánh số thứ tự.
- Căn lề cột theo cú pháp Markdown: `:---` trái, `:---:` giữa, `---:` phải.
- Bảng cần gộp ô dùng thẻ HTML `<table>` với `rowspan` / `colspan`.
- Cú pháp cũ `<!--TABLE_CAPTION: Tên bảng | tbl:users-->` vẫn được chấp nhận.

### 4.4. Công thức toán học (Equations)

```markdown
$$
H(s) = -\sum_{i=1}^{n} p_i \log_2(p_i)
$$ {#eq:entropy}
```

- Công thức căn giữa trang.
- Nhãn số phương trình dạng `(X.Y)` tự động đặt sát lề phải.
- Cũng nhận `\[ ... \]` và `\begin{equation} ... \end{equation}` (hoặc `align`, `gather`) đứng riêng.
- Có thể đặt nhãn bằng `\tag{eq:entropy}` bên trong khối. Cú pháp cũ `<!--MATH_BLOCK: ... | eq:entropy-->` vẫn được chấp nhận.
- Công thức nội dòng: `$E = mc^2$`. Số tiền như `$5 và $10` không bị hiểu nhầm; nếu cần chắc chắn hãy viết `\$5`.

### 4.5. Tham chiếu chéo (Cross-references)

Trong nội dung đoạn văn, sử dụng cú pháp:

- `[@fig:arch]` hoặc `[Hình @fig:arch]` → Biên dịch thành `Hình 2.1`
- `[@tbl:users]` hoặc `[Bảng @tbl:users]` → Biên dịch thành `Bảng 2.1`
- `[@eq:entropy]` → Biên dịch thành `(3.1)`
- Viết không có ngoặc vuông cũng được: `Hình @fig:arch` → `Hình 2.1`

### 4.6. Trích dẫn tài liệu tham khảo (BibTeX)

Tích hợp trực tiếp với cơ sở dữ liệu `references.bib` và extension **VS Code Markdown Notes**:
- **Cấu hình VS Code** (`.vscode/settings.json`):
  ```json
  {
    "vscodeMarkdownNotes.bibtexFilePath": "templates/multi_chapter/references.bib"
  }
  ```
- **Cú pháp trích dẫn trong bài**:
  - Trích dẫn đơn: `[@fowler2018]` hoặc `@fowler2018` → Biên dịch thành `[1]`
  - Trích dẫn kèm vị trí: `[@fowler2018, tr. 15]` → `[1, tr. 15]`
  - Trích dẫn nhiều tài liệu: `[@fowler2018; @bogddt2021]` hoặc `[@fowler2018], [@bogddt2021]` → Tự động chuẩn hóa và sắp xếp tăng dần không khoảng trắng: `[1],[2]`
- **Tự động sinh danh mục**:
  Tại mục `# TÀI LIỆU THAM KHẢO`, tool tự động kết xuất danh sách theo đúng thứ tự xuất hiện trong bài viết và chuẩn hóa theo quy chế ĐATN.

### 4.7. Danh sách, mã nguồn và định dạng chữ

- Danh sách `-` và `1.` (kể cả lồng nhau) thành danh sách thật của Word. Ký hiệu từng cấp chỉnh trong `config.py` (`LIST_BULLETS`).
- Khối mã nguồn đặt giữa hai dòng ` ``` ` được in bằng phông Courier New trên nền xám, giữ nguyên từng ký tự. Dùng được trong danh sách và trích dẫn; khối từ 10 dòng trở xuống không bị cắt sang trang.
- Định dạng chữ: `**đậm**`, `_nghiêng_`, `~~gạch~~`, `` `mã` ``, `H<sub>2</sub>O`, `x<sup>2</sup>`, `[liên kết](https://...)`.
- Sang trang thủ công: viết `\newpage` trên một dòng riêng.
- Chưa hỗ trợ chú thích chân trang (`[^1]`): công cụ cảnh báo và in nguyên văn.

### 4.8. Chú thích tài liệu và Prompt cho AI (HTML Comments)

Toàn bộ nội dung đặt trong các thẻ comment HTML:

```markdown
<!--
Hướng dẫn cho AI:
Viết chi tiết mục 2.2 về thiết kế kiến trúc theo chuẩn microservices...
-->
```

Toàn bộ khối comment này sẽ được bộ lọc loại bỏ hoàn toàn, không xuất hiện trong bản in DOCX/PDF cuối cùng.

---

## 5. Quy chuẩn kỹ thuật được áp dụng

| Thành phần | Quy định | Hiện thực hóa kỹ thuật |
| :--- | :--- | :--- |
| **Khổ giấy & Lề** | A4; Trên: 2.5cm, Dưới: 2.5cm, Trái: 3.0cm, Phải: 2.0cm | Thiết lập đơn vị dxa: Top/Bottom 1417, Left 1701, Right 1134 |
| **Số trang** | Căn giữa, **phía trên đầu trang** | Header (Top Center): Thẻ OOXML `<w:fldSimple w:instr="PAGE"/>` |
| **Khởi tạo số trang** | Bắt đầu từ 1 tại phần đầu tài liệu (Lời cảm ơn), liên tục đến hết | Section 2 cấu hình `<w:pgNumType w:start="1"/>`, Section 3 đánh số tiếp |
| **Trang bìa** | Mẫu Phụ lục 1 có khung viền đôi | Section 1 áp dụng `<w:pgBorders w:val="double"/>`, không có Header/Footer |
| **Đoạn văn (Body)** | Times New Roman 13pt, căn đều hai bên, dãn dòng 1.2, thụt lề 1cm | `w:jc="both"`, `w:line="288"`, `w:firstLine="567"` |
| **Mục lục & Danh mục** | Tự động cập nhật | Nhúng trường Word `TOC` và tự động sinh bảng danh mục Hình/Bảng tĩnh |
