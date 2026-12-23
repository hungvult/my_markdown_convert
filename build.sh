#!/bin/bash
# Script biên dịch Markdown sang DOCX chuẩn ĐATN (thêm --pdf để xuất kèm PDF)
set -euo pipefail

DIR="$( cd "$( dirname "${BASH_SOURCE[0]}" )" && pwd )"
VENV="$DIR/.venv"
PYTHON="$VENV/bin/python"

usage() {
    cat <<EOF
Sử dụng:
  ./build.sh [all]                       Biên dịch cả 2 giải pháp mẫu
  ./build.sh single                      Biên dịch giải pháp File đơn
  ./build.sh multi                       Biên dịch giải pháp Đa chương
  ./build.sh <đường_dẫn> [output.docx] [config.yaml]
                                         Biên dịch file .md hoặc thư mục bất kỳ
  ./build.sh clean                       Dọn dẹp thư mục out/

Mặc định chỉ tạo DOCX, không cần LibreOffice.
Thêm --pdf vào lệnh bất kỳ để xuất kèm PDF (cần LibreOffice), ví dụ: ./build.sh single --pdf
EOF
}

# Khởi tạo môi trường ảo nếu chưa có, bị cài dở, hoặc requirements.txt đã thay đổi
ensure_venv() {
    local stamp="$VENV/.requirements"
    if [ -x "$PYTHON" ] && cmp -s "$DIR/requirements.txt" "$stamp"; then
        return
    fi
    echo "[*] Đang chuẩn bị môi trường ảo Python..."
    if ! python3 -c 'import sys; sys.exit(sys.version_info < (3, 10))'; then
        echo "[LỖI] Cần Python 3.10 trở lên." >&2
        exit 1
    fi
    [ -x "$PYTHON" ] || python3 -m venv "$VENV"
    "$PYTHON" -m pip install --quiet --disable-pip-version-check -r "$DIR/requirements.txt"
    cp "$DIR/requirements.txt" "$stamp"
}

build_target() {
    local input_path="$1" output_path="$2" config_path="${3:-}"
    echo "=========================================================="
    echo "Input  : $input_path"
    echo "Output : $output_path"
    if [ -n "$config_path" ]; then echo "Config : $config_path"; fi
    echo "----------------------------------------------------------"

    PYTHONPATH="$DIR" "$PYTHON" -m md2docx.cli build "$input_path" -o "$output_path" \
        ${config_path:+-c "$config_path"} $PDF_FLAG
}

PDF_FLAG=""
ARGS=()
for arg in "$@"; do
    case "$arg" in
        --pdf) PDF_FLAG="--pdf" ;;
        -h|--help) usage; exit 0 ;;
        -*)
            echo "[LỖI] Tùy chọn không hợp lệ: $arg" >&2
            usage >&2
            exit 1
            ;;
        *) ARGS+=("$arg") ;;
    esac
done
set -- ${ARGS[@]+"${ARGS[@]}"}

MODE="${1:-all}"

case "$MODE" in
    help)
        usage
        ;;
    clean)
        rm -rf "$DIR/out"
        echo "[THÀNH CÔNG] Đã xóa thư mục out/"
        ;;
    single)
        ensure_venv
        build_target "$DIR/templates/single_file" "$DIR/out/single_file/output.docx"
        ;;
    multi)
        ensure_venv
        build_target "$DIR/templates/multi_chapter" "$DIR/out/multi_chapter/output.docx"
        ;;
    all)
        ensure_venv
        status=0
        build_target "$DIR/templates/single_file" "$DIR/out/single_file/output.docx" || status=1
        build_target "$DIR/templates/multi_chapter" "$DIR/out/multi_chapter/output.docx" || status=1
        exit "$status"
        ;;
    *)
        # Chế độ truyền trực tiếp đường dẫn tùy biến
        if [ ! -e "$MODE" ]; then
            echo "[LỖI] '$MODE' không phải là lệnh, cũng không phải đường dẫn tồn tại." >&2
            usage >&2
            exit 1
        fi
        ensure_venv
        build_target "$MODE" "${2:-$DIR/out/output.docx}" "${3:-}"
        ;;
esac
