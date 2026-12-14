# ThơmCare — Phần mềm Bán hàng & Quản lý Nhà thuốc Nguyễn Bàng

Phần mềm web chạy trực tiếp trên máy tính Windows (thuần Python 3.12+, không phụ thuộc thư viện ngoài; dữ liệu lưu gọn trong `pharmacy.db`).

## Khởi động nhanh 1-click tại quầy
- Nhấp đúp **`Mo_ThomCare.bat`** để bật server (`0.0.0.0:8088`) và tự mở trình duyệt tại `http://127.0.0.1:8088`.
- Lần đầu cho máy/điện thoại khác cùng Wifi nhà thuốc truy cập: chạy **`Mo_Cong_Wifi_8088.bat`** (quyền Administrator).
- Sao lưu dữ liệu an toàn bất cứ lúc nào: chạy **`Sao_Luu_Du_Lieu.bat`** (tạo file dự phòng trong `backups/`).
- Đóng gói chỉ phần code để nâng cấp ra máy quầy (không ghi đè `pharmacy.db`): chạy **`Dong_Goi_Cap_Nhat_Code.bat`**.
- Xem hướng dẫn chi tiết từng bước trong file **`HUONG_DAN_CAI_DAT_O_QUAY.txt`**.

## Tài khoản & Biến môi trường khởi tạo
Khi khởi tạo database lần đầu (`staff` trống), hệ thống đọc mã PIN ban đầu (ít nhất **8 chữ số**) từ 2 biến môi trường:
- `OWNER_INITIAL_PIN` — PIN ban đầu cho tài khoản **Chủ nhà thuốc** (`thom`)
- `STAFF_INITIAL_PIN` — PIN ban đầu cho tài khoản **Nhân viên bán hàng** (`phuong`)
- `DB_PATH` — Đường dẫn file SQLite (ví dụ `/data/pharmacy.db` khi deploy kèm Volume trên Railway)
- `TZ` — Múi giờ hệ thống (ví dụ `ICT-7`)

> Sau khi đăng nhập lần đầu, chủ nhà thuốc **Trần Thơm** có thể tự đổi PIN hoặc phân quyền nhân viên ngay trong mục **⚙️ Phân quyền**.
