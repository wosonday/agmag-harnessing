# Điều phối bốn vai trò với AGM 0.12.0

Dùng quy trình này khi giao việc song song trên Windows và Ubuntu-D. Nếu dự án có quy định riêng, đối chiếu [thứ tự ưu tiên](../AGENTS-TUTORIAL.md) trước khi chia việc. Chế độ trực tiếp vẫn áp dụng cho dự án đã chọn [Direct Mode](DIRECT-MODE.md).

## Phân công

| Vai trò | Việc giao | Bằng chứng bàn giao |
|---|---|---|
| Codex Windows | Chia phạm vi, điều phối, tích hợp, kiểm tra Windows và theo dõi CI | SHA gốc, diff đã kiểm, kết quả từng hệ và SHA trên remote |
| Codex WSL | Lập trình bậc `vừa`/`mạnh` (`openai/gpt-6.1-sol`) và kiểm thử Linux trong Ubuntu-D | Tệp đã sửa, `skills_applied:`, lệnh, mã thoát, kết quả và phần chưa thử |
| Agy Win / WSL (`agy-gemini` + `agy-3p`) | Phân tích độc lập, rà diff chéo họ (`agy-gemini@wsl` `hydrogen-high`/`neon-high` ↔ **`agy-3p@wsl` `claude-sonnet-5-5-high`/`claude-opus-5-5-high`**) và lập trình bậc `vừa`/`mạnh` trên cả `win` và `wsl` (`gemini-4-hydrogen-medium` / `gemini-4-neon-medium` + **`claude-sonnet-5-5-medium` / `claude-opus-5-5-medium`**) để không bỏ phí cửa sổ 5h/tuần | Phát hiện kèm tệp, dòng, `class:`, `required_skills:` (nếu cần sửa) hoặc patch đã kiểm theo đúng SHA |
| OpenCode Free (`opencode/deepseek-v4.1-flash-free`) | `explore` chỉ đọc và worker bậc `nhanh` (1–2 tệp lá có lint/test sẵn) | Patch hoặc tệp được giao, `skills_applied:`, phép thử âm và hướng dẫn chạy lại |

Mỗi tệp có một người ghi. Nếu hai người cùng đề xuất sửa một tệp, một người tạo patch, người còn lại gửi đề xuất riêng để Codex Windows tích hợp. Không tự duyệt cùng họ model: code do **`agy-gemini`** viết ưu tiên rà chéo họ bằng **`agy-3p@wsl`** (`claude-sonnet-5-5-high` / `claude-opus-5-5-high`) hoặc **Codex** chỉ đọc; code do **`agy-3p`** viết rà chéo bằng **`agy-gemini@wsl`** (`hydrogen-high`/`neon-high`) hoặc Codex chỉ đọc. Codex ở hai môi trường vẫn cùng họ model. Worker chỉ được dùng đúng skill do Architect / CEO / Reviewer chỉ định qua Brief.

## Chuẩn bị trên Windows

Dùng [cấu hình tài khoản và quy trình nâng cấp](AGM-0.4.0-GUIDE.md#15-agm-0120). Chỉ daemon Windows quản lý DB chung. Kiểm tra cả cảnh báo từng distro trong JSON.

```powershell
git status -sb
git rev-parse HEAD
agm --version
agm daemon status --json
agm sys --check --json
agm quota --account win --refresh --json
agm quota --account wsl --refresh --json
agm cost --by account
opencode models | Select-String 'opencode/deepseek-v4.1-flash-free'
```

Giao mỗi nhánh một worktree, một ID và một thư mục build. Ghi SHA gốc, `files_allowed`, tiêu chí nghiệm thu, kỹ năng đã kiểm và người duyệt vào brief. Tách `CARGO_TARGET_DIR` cả khi thử patch sai rồi quay lại bản đúng. Dùng thư mục Linux cho build WSL. Không chạy thử nghiệm DB trên `AGM_HOME` đang dùng.

## Chạy song song

Ví dụ dưới đây giả định từng worktree đã có brief tương ứng. Thay đường dẫn và ID trước khi chạy. Nếu giới hạn worker đã đầy, chia đợt. Giữ giới hạn và ngân sách khi gọi CLI trực tiếp.

```powershell
agm spawn codex --account wsl --task linux-check --cwd D:\work\linux-check -- exec --sandbox workspace-write "Read .agents/tasks/linux-check.md. Implement the scoped change and run the Linux tests."
agm spawn agy --account wsl --task review-check --role reviewer --cwd D:\work\review-check -- --mode plan --print "Read REVIEW-INPUT.md. Check the supplied diff and SHA. Report findings without edits."
```

Trong worktree của worker bậc `nhanh` (tệp lá có test), khóa model OpenCode Free bằng ID đầy đủ và dùng agent dự án đã khóa quyền đọc theo `skill_refs:` (hoặc gắn `agm mcp --role worker --skills <csv>`). Với bậc `vừa`/`mạnh`, chạy **Codex WSL** ở trên hoặc **`agy` effort `medium`**:

```powershell
# Bậc nhanh (1-2 tệp lá có lint/test): OpenCode Free
$null | opencode run --agent worker-fast --model opencode/deepseek-v4.1-flash-free "Read .agents/tasks/test-check.md. Use only skill_refs, change only files_allowed, and report skills_applied and exact results."

# Bậc vừa / mạnh trên agy-gemini (Win hoặc WSL): effort medium
agy --model gemini-4-hydrogen-medium --mode accept-edits --sandbox -p="Read .agents/tasks/mid-check.md. Follow only skill_refs and edit only files_allowed."

# Bậc vừa / mạnh trên agy-3p (Win hoặc WSL, tận dụng hạn mức Claude riêng của agy):
agy --model claude-sonnet-5-5-medium --mode accept-edits --sandbox -p="Read .agents/tasks/mid-3p.md. Follow only skill_refs and edit only files_allowed."
# Hoặc rà độc lập khác họ cho code Gemini / Codex bằng agy-3p@wsl:
agm spawn agy --account wsl --task review-3p --role reviewer --cwd D:\work\review-3p -- --model claude-sonnet-5-5-high --mode plan --print "Read REVIEW-INPUT.md. Check the supplied diff and SHA. Report findings without edits."
```

Các tên `worker-fast`, `worker-mid` và `worker-strong` vẫn mô tả bậc việc trong [rubric SNC](SKILL-ROUTING.md): `worker-fast` dùng OpenCode Free cho tệp lá; `worker-mid` dùng `agy-gemini` (`gemini-4-hydrogen-medium`), **`agy-3p`** (`claude-sonnet-5-5-medium`, trên `win` hoặc `wsl`) hoặc Codex WSL; `worker-strong` dùng **Codex** (`openai/gpt-6.1-sol`), **`agy-gemini`** (`gemini-4-hydrogen-medium` / `gemini-4-neon-medium`) và **`agy-3p`** (`claude-sonnet-5-5-medium` / `claude-opus-5-5-medium`). Kiểm `agm quota --refresh` và `agm quota --account wsl --refresh` để phân tải đều cả `agy-gemini`, `agy-3p` và `codex`; giữ Extra Usage / pay-as-you-go luôn TẮT. Nếu hết quota, giữ diff và báo phần còn lại cho điều phối viên.

Khi dùng script Bash thay cho CLI trực tiếp, ghi `HC_TERMINAL_ID`, `AGM_ACCOUNT`, thư mục làm việc và mã thoát. Đối chiếu `agm ps --json` với kết quả thật vì terminal có thể hiển thị tên chương trình bọc. Agy có thể phân tích yêu cầu từ đầu. Để duyệt bản cuối, gửi lại diff và SHA sau tích hợp.

## Kiểm tra và push

1. Codex Windows đọc diff, chạy test liên quan, kiểm tra mã thoát và số test thực chạy. Với Rust, `--exact` có thể trả 0 khi không chọn được test nào. Chạy test cha để tạo đúng fixture và môi trường của test con.
2. Sau khi được phép push, chạy khối lệnh dưới đây trong từng worktree đã kiểm tra. Có thể chạy đồng thời với nhánh khác đích. Thay tên nhánh mẫu và nhập SHA đầy đủ từ biên bản duyệt. Không dùng force.
3. Chỉ Windows ghi `BRANCHES.md` qua `agm branch set`. Kiểm tra CI theo từng SHA. Một lượt push không tự xác nhận review, merge, triển khai hoặc di chuyển tag.

```powershell
$branch = 'test/linux-check'
$approved = Read-Host 'SHA đã duyệt'
$sha = git rev-parse HEAD
if ($LASTEXITCODE -or $sha -ne $approved -or (git branch --show-current) -ne $branch -or (git status --porcelain)) { throw 'Check branch and worktree' }
git push origin "${sha}:refs/heads/$branch"
if ($LASTEXITCODE) { throw 'Push failed' }
$remote = git ls-remote origin "refs/heads/$branch"
if ($LASTEXITCODE -or ($remote -split '\s+')[0] -ne $sha) { throw 'Remote SHA mismatch' }
```

Khi nhiều nhiệm vụ cùng nhắm một nhánh, Codex Windows tích hợp tuần tự rồi kiểm tra lại. Nếu có commit mới sau review, cập nhật bằng chứng theo SHA mới.

## Lần thử trên agmag

Ngày 12/12/2026, Codex WSL sửa kiểm tra `--exact`, Agy WSL rà độc lập và DeepSeek đề xuất kiểm tra đối số bàn giao. Lượt đầu dùng Flash, sau đó chuyển worker sang Pro. Script do Pro viết đã kiểm tra riêng trên Windows cả test cha, test con và tên không khớp. Bản tích hợp đạt 62 test rotation trên Windows và 60 trên Ubuntu-D. Hai phép thử cố tình dùng sai tên test con và sai ID đầu việc đều thất bại như dự kiến. [Patch trên nhánh thử](https://github.com/wosonday/agmag/commit/8e50d8ca056d988d68d6c46cf7ce1a6755861376) chỉ sửa test. Số test trên chỉ áp dụng cho lần chạy này.
