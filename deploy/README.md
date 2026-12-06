# ELIO trên VM Azure

Môi trường đích là `elio-vm`, Azure East Asia, Ubuntu 24.04 x86_64 (Bash, Python 3.12, Docker Compose và AzCopy), domain `eliolms.me`. Docker Compose giữ MySQL, API và mạng database private. Caddy dùng cổng 80/443, dữ liệu chứng chỉ nằm trong volume riêng. Image API và frontend được build cho `linux/amd64`.

## Cài đặt lần đầu

1. Đặt các file trong thư mục này tại `/opt/elio`. Đặt owner phù hợp cho tài khoản vận hành Docker, giữ quyền thư mục phát hành và cấu hình ở mức private. Trên VM tạo hoặc chỉnh owner hai thư mục mount `/var/lib/elio/private` và `/var/lib/elio/credential-outbox` thành UID/GID **10001:10001**, mode **700**. Giữ `/var/backups/elio` riêng, cho tài khoản vận hành quyền ghi. MySQL lưu vào named volume `mysql_data` trên đĩa VM.
2. Tạo `/opt/elio/.env` từ `.env.example` với mode **600**. Đặt hai mật khẩu MySQL riêng. Đặt `ELIO_DATABASE_URL` dùng service `db` và đúng schema/user/mật khẩu, URL-encode mật khẩu nếu cần. Không ghi cấu hình môi trường thật vào Git, output CI hoặc lệnh in cấu hình Compose. Khi kiểm tra cấu hình dùng `docker compose config --quiet`.
3. Tạo SSH key riêng cho tài khoản deploy. Xác nhận host key qua kênh quản trị VM trước khi đưa vào `ELIO_SSH_KNOWN_HOSTS`. Nếu GHCR private, cấp cho VM token pull `read:packages` với quyền trên hai package, dùng `docker login ghcr.io --password-stdin`. Trong từng repo đặt biến `ELIO_SSH_HOST`, `ELIO_SSH_USER`, secret `ELIO_SSH_KEY`, `ELIO_SSH_KNOWN_HOSTS` ở môi trường `production`. **Chưa bật** biến cấp repo `ELIO_DEPLOY_ENABLED` cho đến khi bootstrap thành công.
4. Lấy digest và commit SHA của hai image đã qua workflow publish. Trên VM chạy `./deploy.sh bootstrap FE_IMAGE FE_SHA BE_IMAGE BE_SHA`, trong đó image theo dạng `ghcr.io/owner/repo@sha256:...`. Script chạy MySQL readiness, gọi `python -m scripts.migrate` bằng image backend mới, khởi động dịch vụ và kiểm tra HTTPS, API live/ready/version, frontend version và route SPA. Sau bootstrap bật `ELIO_DEPLOY_ENABLED=true` ở hai repo để lần push `main` đạt CI tự gọi deploy. Xác nhận cookie Secure và CSRF qua thao tác đăng nhập trên HTTPS bằng tài khoản dành cho demo. Script tự động chỉ kiểm tra endpoint và phiên bản.
5. Bootstrap admin qua script operator `python -m scripts.create_admin` trong service API, đọc hướng dẫn bằng `--help`. Cấp tài khoản demo bằng quy trình hiện có. Giữ các mật khẩu tạm trong outbox của operator. Không chạy dev seed trên VM.

Các workflow từ hai repo gọi cùng script cố định trên VM. Lệnh deploy dừng PDF worker trước khi migrate, khởi động lại khi release qua smoke và chỉ chạy worker khi profile được bật. Script giữ khóa chung và ghép image của repo đang phát hành với image counterpart hiện chạy. `.current-release` và `.previous-release` giữ cặp image/digest cùng Git SHA. Sau smoke lỗi script quay lại cặp trước khi có release hợp lệ. Khi migration lỗi, kiểm tra schema trước khi retry, đặc biệt nếu MySQL đã áp dụng một phần DDL. Chạy `./deploy.sh rollback` để dùng cặp đã lưu, với điều kiện migration mở rộng tương thích. Tắt profile `pdf-import` trước khi quay về image backend cũ chưa hỗ trợ PDF worker. Đồng bộ các file vận hành tại `/opt/elio` qua kênh quản trị khi chúng thay đổi.

## Worker và backup

Trên host, dùng cron hoặc systemd timer dưới tài khoản vận hành. Ví dụ lịch cron (giờ VM), chuyển output vào journal qua cơ chế thu log hiện có hoặc dùng cron mail.

```cron
* * * * * /opt/elio/run-worker.sh --process-quizzes
*/5 * * * * /opt/elio/run-worker.sh --cleanup-staging
15 2 * * * /opt/elio/backup.sh
```

Worker chạy từng batch trong container một lần. Khóa theo tác vụ ngăn chạy chồng, khóa chia sẻ ngăn chạy trong lúc deploy/backup. Theo dõi timestamp `worker_succeeded` của từng job và mã thoát khi timeout hoặc lỗi. Chọn log rotation cho hệ thống thu log trên host. UptimeRobot theo dõi `https://eliolms.me/health/ready` riêng. PDF worker chạy bằng service `pdf-worker` và nhận job có lease. Để cấp worker, đặt `COMPOSE_PROFILES=pdf-import` và cấu hình provider trong `.env`, rồi tại `/opt/elio` chạy `(source ./common.sh; load_release "$current_release"; compose --profile pdf-import up -d pdf-worker)` bằng Bash. Chỉ service này nhận key Gemini và có mạng egress riêng. Healthcheck kiểm heartbeat mới trong 120 giây. Mặc định profile này tắt.

`backup.sh` chờ worker đang chạy, giữ khóa deploy, tạm ngừng PDF worker nếu đang chạy, ngừng API rồi chụp dump MySQL cùng cây tệp private. Cây này gồm `files/` và phải chứa cả thư mục nguồn PDF còn hiệu lực khi Task 6b được bật. Credential outbox là mount riêng. Script khởi động lại API và worker đã dừng trước khi tải lên container private `elio-backups` bằng AzCopy và Managed Identity, lưu release/migration và checksum cùng bộ backup. Kiểm tra lịch giữ bản sao theo ngân sách Azure và thời gian gián đoạn đo được.

Tải nguyên bộ backup xuống thư mục riêng và chạy `./restore.sh DOWNLOADED_BACKUP_DIR NEW_RESTORE_DIR`. Script kiểm SHA-256 trước khi giải nén, tạo container MySQL và volume riêng, dùng schema `elio_restore` và mạng `none`. Mật khẩu ngẫu nhiên ghi trong `NEW_RESTORE_DIR/mysql.env` với quyền private. Khi diễn tập với API, dùng container API và mạng thử riêng, đưa MySQL restore vào đúng mạng thử, sửa DSN và mount `NEW_RESTORE_DIR/private`. Giữ timer/vận hành production tách khỏi hệ thống restore. So sánh biên nhận V1, lịch sử V1/V2, SHA-256 của bytes tải và replay V1 giữ V2 như mô tả trong runbook Task 5. Ghi thời gian tính từ khi bắt đầu restore đến khi smoke đạt.

## Kiểm chứng cục bộ

Xem README repo backend để chạy Ruff, migrate và pytest bằng MySQL test có schema kết thúc `_test`. Trong repo frontend, chạy `HUSKY=0 npm ci`, `npm run check`, `npm test` và build riêng với `VITE_DATA_SOURCE=api` và `mock`. Tạo checkout/thư mục test riêng và dùng mật khẩu giả. Hai workflow dùng cùng lệnh và không nhận credential thật cho job CI.

## Vận hành sau bàn giao

Mốc xác minh 06/12/2026: `elio-vm` trong `elio-rg`, East Asia, `Standard_B2als_v2`, IP tĩnh `52.175.52.180`, domain `eliolms.me`. Hai image GHCR đang để public theo quyết định triển khai. GitHub Actions đã tự deploy cả hai repo. Dùng mục release SHA/digest và log trong hồ sơ nghiệm thu Task 6 để đối chiếu đúng lượt chạy.

### Kiểm tra sau deploy hoặc khởi động VM

```sh
curl -fsS https://eliolms.me/health/live
curl -fsS https://eliolms.me/health/ready
curl -fsSI https://eliolms.me/health/ready
curl -fsS https://eliolms.me/health/version
curl -fsS https://eliolms.me/frontend-version.txt
```

Đối chiếu hai SHA với `/opt/elio/.current-release` và digest trong lượt publish. Tại VM kiểm tra `systemctl list-timers --all 'elio*'`, nhật ký `worker_succeeded` của từng unit và trạng thái healthy của PDF worker. Lịch đã chạy: quiz mỗi phút, staging mỗi 5 phút. UptimeRobot Free dùng HEAD readiness mỗi 5 phút. [Monitor](https://dashboard.uptimerobot.com/monitors/804925883)

### Lấy lại một bản backup từ Azure Blob

Thực hiện trên VM bằng tài khoản vận hành. Chọn đúng ID bundle từ log backup. Biến dưới đây trỏ bộ production đã restore thử. Chạy `./backup.sh` trong cửa sổ bảo trì nếu cần chụp thêm. Lịch tự động ở trên là ví dụ, lượt bàn giao xác nhận các lần backup gọi thủ công.

```sh
cd /opt/elio
bundle=20261206T030028Z.5oBPC0
downloads="$(mktemp -d)"
AZCOPY_AUTO_LOGIN_TYPE=MSI azcopy copy \
  "https://eliobackup31024.blob.core.windows.net/elio-backups/${bundle}" \
  "$downloads/" --recursive=true
./restore.sh "$downloads/$bundle" "$downloads/restored"
```

Đối chiếu `SHA256SUMS`, hệ thống restore riêng và migration trước khi chạy smoke. Với bản có dữ liệu kiểm chứng, dùng prefix `restore-fixtures/20261206T023731Z.9SP9yl` trên Blob, tên thư mục tải về là phần cuối của prefix. Kiểm tra biên nhận V1/V2, bản hiện hành, replay và SHA-256 theo log bàn giao. Giữ dữ liệu tải về ở thư mục riêng quyền hạn chế. Sau phép thử chỉ dọn các container, volume và thư mục cô lập đã tạo cho lần đó.

### Deallocate để tiết kiệm credit

Sắp trước cửa sổ ngừng dịch vụ, báo người xem demo và tạm pause monitor readiness nếu phù hợp. Tắt từ trong guest có thể vẫn giữ VM ở trạng thái cấp phát. Dùng Azure Portal **Stop** và xác nhận **Stopped (deallocated)**, hoặc dùng Azure CLI đã đăng nhập đúng subscription:

```sh
az vm deallocate --resource-group elio-rg --name elio-vm
az vm get-instance-view --resource-group elio-rg --name elio-vm \
  --query "instanceView.statuses[?starts_with(code, 'PowerState/')].displayStatus" -o tsv
az vm start --resource-group elio-rg --name elio-vm
```

Chỉ chạy lệnh `start` khi cần phục vụ trở lại. Khi deallocated, phí compute dừng. Đĩa, IP tĩnh và Blob vẫn có thể tính phí. CD, worker, timer và đường dẫn công khai gián đoạn trong lúc VM tắt. Sau khi bật lại, xác minh DNS/IP, Docker, timer, cả hai SHA và HTTPS rồi resume monitor. Chưa diễn tập deallocate trong lượt nghiệm thu. [Trạng thái và tính phí Azure VM](https://learn.microsoft.com/en-us/azure/virtual-machines/states-billing) · [Azure CLI](https://learn.microsoft.com/en-us/cli/azure/vm#az-vm-deallocate)
