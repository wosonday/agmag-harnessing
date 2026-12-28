# Sổ lỗi harness: lỗi đã gặp, vì sao và cách khắc phục

Tài liệu này dành cho người hoặc agent sẽ cập nhật bộ harness. Mỗi mục ghi: chuyện gì xảy ra, vì sao, và đã sửa thế nào.

- **Phiên bản được rà:** `ef1f60c` (2026-12-21, `agm` 0.12.0). Rà và sửa cùng ngày 2026-12-26.
- **Nguồn:** nhật ký, bản duyệt và báo cáo của hai dự án Python dùng harness này, cộng với lần đọc lại các script và thử trong kho git tạm.
  - "Dự án nguồn": từ 2026-11-19 đến 2026-12-26.
  - "Dự án thứ hai": từ 2026-12-22 đến 2026-12-26, một phiên Claude điều phối, 33 brief, 66 bản duyệt, 25 nhật ký. Các mục từ HI-50 đến HI-79 là của dự án này.
- **Trạng thái:** mọi lỗi của script (mục 2), HI-20, HI-22 và HI-60 đã sửa. Mỗi bản sửa có test cho ca lỗi và ca sạch gần giống. Phần còn mở nằm ở [mục 1.2](#12-còn-mở).
- **Không lặp lại:** bài học về Windows, `hc`, OpenCode, `agy` và Copilot đã có trong [WINDOWS-AGENT-RUNTIME.md](WINDOWS-AGENT-RUNTIME.md). Mục 4 chỉ ghi phần còn thiếu ở đó.

## 1. Tóm tắt

Vấn đề lớn nhất: **cổng kiểm có thể báo "đạt" trong khi thật ra chưa đạt.** Có bảy dạng:

- script bỏ sót (HI-01 đến HI-08, HI-51, HI-80 đến HI-87, HI-91 đến HI-98, HI-106, HI-108, HI-109, HI-114, HI-117);
- cổng tin bản brief mà chính người làm đã sửa (HI-50), hoặc không có gì để so (HI-78);
- script không đọc được dữ liệu nhưng in `0`, trông như không có lỗi (HI-54, HI-57);
- lệnh gọi làm mất mã lỗi (HI-20);
- mã đổi sau khi đã duyệt (HI-90);
- quy tắc chỉ nằm trong văn bản nên không ai biết khi bị quên (HI-13, HI-14, HI-58);
- số liệu ghi tay đã cũ (HI-24).

Tốn công nhất lại là những câu **không hỏi người dùng khi bắt đầu** (HI-60, HI-61). Năm câu đó nay nằm ở [README, bước 2](../README.md#2-ask-the-user-first).

### 1.1. Script nào sửa mục nào

| Script | Nay làm được gì | Mục | Test |
|---|---|---|---|
| `scripts/check_guardrails.py` | Đọc brief đã commit; đọc mọi dòng thêm mới; kiểm cả việc chưa commit; chỉ cho qua đúng phần cấu hình đã duyệt | HI-01 đến HI-04, HI-12, HI-16, HI-50 đến HI-53, HI-78, HI-80 đến HI-87, HI-91 đến HI-95, HI-104 đến HI-109, HI-117, HI-119, HI-121 | `test_gate_reading`, `test_gate_config`, `test_gate_scope`, `test_guardrail_examples` |
| `templates/check_review.py` | Đọc thẻ `class:` ở giữa dòng; đối chiếu kết luận với Blocker; chặn dữ liệu riêng tư; nhận ra mã đã đổi sau khi duyệt | HI-05 đến HI-08, HI-21, HI-54 đến HI-56, HI-90, HI-98, HI-100, HI-109, HI-110, HI-112, HI-123 | `test_reviews`, `test_templates` |
| `templates/ratchet_report.py` | Nêu tên các bản không đạt mà nó không đọc được thẻ | HI-09, HI-54, HI-89 | `test_reviews` |
| `templates/check_notes.py` (mới) | Kiểm nhật ký và `HANDOFF.md` | HI-10, HI-14 | `test_notes` |
| `templates/check_brief.py` | Từ chối mẫu như `src/**` trong `files_allowed` | HI-15 | `test_templates` |
| `templates/build_review.py` (mới) | Dựng thư mục cho reviewer, dừng khi thiếu một file đã gọi tên | HI-22, HI-96, HI-101, HI-102 | `test_build_review` |
| `templates/release_gate.py` (mới) | Chạy mọi cổng trước khi push; không bao giờ tự push | HI-20, HI-58, HI-96, HI-97, HI-99, HI-103, HI-110 | `test_release_gate` |
| `templates/check_push.py`, `check_push.toml`, `pre-push` (mới) | Chặn phần nội bộ và dữ liệu riêng tư ngay trong `git push` | HI-60, HI-96, HI-98, HI-111, HI-113, HI-114, HI-120, HI-123 | `test_push` |
| `scripts/wsl_agent.sh` | Ghi mọi lượt hỏng vào nhật ký của việc đó, kèm nguyên nhân; nhận cả đường dẫn tương đối | HI-57, HI-115 | `test_wsl_agent_impl` |
| `scripts/codex_profiles.py` | Cho Codex ghi `.agents/log/`, brief vẫn chỉ đọc; bản sao lưu giữ quyền của file gốc | HI-59, HI-118 | `test_codex_profiles` |
| `scripts/agm_run.sh`, `scripts/lint_harness.py` | Bỏ đường dẫn cá nhân, thêm mã lint `SEC002`; `SEC001` nhận thêm nhiều loại khóa | HI-13, HI-98, HI-111 | `test_harness_routing` |
| Mọi script và bộ test | In được tiếng Việt trên Windows; harness đạt cổng của chính nó | HI-11, HI-79, HI-88 | `test_own_code` |

### 1.2. Còn mở

| Việc | Mục | Vì sao chưa làm |
|---|---|---|
| `agm` đọc thẻ `class:` ở giữa dòng, nhận bốn tên lỗi mới, không đếm tiêu đề `## Blocker` là một lỗi | HI-54, HI-55, HI-56 | `agm` nằm ở kho khác và có bản riêng của các quy tắc này. Trong lúc chờ: để thẻ ở dòng riêng như [mẫu](../AGENTS-TUTORIAL.md#23-chuẩn-hóa-bàn-giao-không-forward-lịch-sử-hội-thoại), và tin số liệu của `ratchet_report.py` hơn `agm ratchet report` |
| `agm` coi `files_allowed` là mẫu, còn các script so từng đường dẫn | HI-15 | Như trên. Liệt kê từng file thì đúng với cả hai |
| Chép các script mới sang từng dự án | mọi mục | Mỗi dự án là một đợt riêng, theo [README, bước 3](../README.md#3-attach-the-harness-to-a-repository) |
| Lỗi của công cụ ngoài | HI-30 đến HI-37 | Không sửa được từ đây; cách tránh ở mục 4 |

## 2. Lỗi trong script kiểm tra (đã sửa)

Loại "đã gặp" nghĩa là lỗi xảy ra trong công việc thật. "Tìm khi rà" nghĩa là tái hiện được ngày 2026-12-26 trong kho tạm, chưa thấy gây hại.

### 2.1. `check_guardrails.py` bỏ sót lỗi

#### HI-01. Một dòng bắt đầu bằng `++ ` tắt kiểm tra cho phần còn lại của file

- **Loại:** tìm khi rà.
- **Hiện tượng:** thêm một dòng có nội dung `++ heading`, dòng `import os  # noqa` ở phía sau không bị phát hiện. Kết quả: `0 violations`.
- **Vì sao:** trong diff, dòng thêm mới có dấu `+` ở đầu nên thành `+++ heading`. Script coi mọi dòng `+++ ` là tên file mới, nên bỏ qua phần sau.
- **Đã sửa:** script đọc số dòng xóa và thêm trong `@@ -a,b +c,d @@`. Chưa đọc hết số dòng đó thì không dòng nào được coi là tiêu đề.

#### HI-02. `# NOQA` viết hoa không bị phát hiện

- **Loại:** tìm khi rà.
- **Vì sao:** script phân biệt chữ hoa, còn `ruff` thì không, nên lệnh tắt lint vẫn có tác dụng mà cổng không thấy.
- **Đã sửa:** tìm không phân biệt chữ hoa.

#### HI-03. Các cách tắt kiểm tra khác chưa có trong danh sách

- **Loại:** tìm khi rà, và tìm thêm trong lúc sửa.
- **Hiện tượng:** những dòng này đều được qua:
  - `# mypy: ignore-errors`, `# pylint: disable=all`, `# flake8: noqa`;
  - `# ruff: disable[...]`, `# ruff: ignore[...]`, `# ruff: file-ignore[...]`;
  - `# pyright: basic`, `# pyright: reportMissingImports=false`;
  - `/* eslint no-console: "off" */`;
  - `#[cfg_attr(all(), expect(dead_code))]`;
  - `with contextlib.suppress(Exception):`.
- **Vì sao:** danh sách chỉ có vài cách viết quen thuộc. Còn `contextlib.suppress` làm việc y hệt `try/except/pass` nhưng không phải khối `try`, nên `GUARD007` không thấy.
- **Đã sửa:** thêm mọi cách trên. `contextlib.suppress` theo cùng luật với `try/except`: cần chú thích `# boundary:`, và bị cấm trong `domain/**` và trong test.
- **Chưa thử với công cụ thật:** mẫu của `mypy` và `pylint` lấy từ tài liệu của chúng. Mẫu của `ruff`, `basedpyright` và `eslint` đã thử.

#### HI-04. Thay đổi chưa commit vẫn được báo `0 violations`

- **Loại:** đã gặp. Ngày 2026-11-19, bản duyệt chỉ xem `git diff main...HEAD` nên bỏ sót các sửa đổi chưa commit. Ở dự án thứ hai, người dùng tự commit nên lúc kiểm luôn có việc chưa commit.
- **Vì sao:** script so hai commit, không nhìn thư mục làm việc. Câu kết quả lại không nói điều đó.
- **Đã sửa:** khi còn việc chưa commit, script in thêm `Not checked: 1 uncommitted change`. `--worktree` kiểm các file đúng như trong thư mục. `--require-clean` dừng với mã 2.

#### HI-50. Người làm tự nới `files_allowed` mà cổng vẫn báo đạt

- **Loại:** tìm khi rà. Thói quen dẫn tới nó thì đã gặp: điều phối viên ghi chính brief vào `files_allowed` cho cổng khỏi báo lỗi.
- **Hiện tượng:** brief chỉ cho sửa `src/a.py`. Nhánh sửa thêm `src/other.py`, rồi sửa luôn brief cho khớp. Kết quả: `0 violations`.
- **Vì sao:** script đọc brief trong thư mục làm việc, tức là bản người làm vừa sửa, không phải bản đã giao.
- **Đã sửa:** `--brief .agents/tasks/<ID>.md` đọc bản đã commit ở `--base`; không có thì đọc trong `.git/internal` ([hai kho](TWO-REPOSITORIES.md)). Chưa commit, hoặc không ghi file nào, thì dừng với mã 2.

#### HI-51. Đổi cấu hình `basedpyright` không bị phát hiện

- **Loại:** tìm khi rà.
- **Hiện tượng:** đổi `typeCheckingMode` trong `[tool.basedpyright]` từ `"strict"` sang `"off"`. Kết quả: `0 violations`.
- **Vì sao:** script chỉ so bốn mục `ruff`, `mypy`, `pyright`, `pytest`.
- **Đã sửa:** so mọi mục `[tool.*]`, chỉ miễn cho công cụ đóng gói (`uv`, `setuptools`, `hatch`, `poetry`...) và triển khai (`vercel`). Liệt kê thứ được phép thay vì thứ bị cấm thì công cụ mới không lọt.

#### HI-52. Người dùng đã đồng ý đổi cấu hình, cổng vẫn đỏ và không chỉ lối đi

- **Loại:** đã gặp bốn lần trong một đợt.
- **Hiện tượng:** người dùng duyệt thay đổi `[tool.ruff]`, cổng vẫn báo `GUARD002`. Điều phối viên kết luận sai rằng cổng không có cách ghi nhận sự đồng ý, và đã báo người dùng như vậy.
- **Vì sao:** thông báo không nêu cờ `--allow-config-change`. Cờ này lại tắt hẳn `GUARD002`: một workflow CI mới cũng lọt qua cùng lúc.
- **Đã sửa:** thông báo ghi sẵn cờ cần dùng, ví dụ `--allow-config-change pyproject.toml:tool.ruff`. Cờ chỉ cho qua đúng phần nó nêu tên. Script liệt kê mọi mục đã đổi, không dừng ở mục đầu tiên.

#### HI-53. Không tìm thấy nhánh gốc hoặc brief, thông báo không nói ra điều đó

- **Loại:** nhánh gốc: đã gặp; brief: tìm khi rà.
- **Hiện tượng:** sai tên nhánh thì chỉ thấy `fatal: Needed a single revision`. Sai đường dẫn brief thì mọi file, kể cả file được phép, đều bị báo `GUARD004`.
- **Vì sao:** script in nguyên văn lỗi của git, mà câu đó không có tên nhánh. Cờ `--files-allowed` nhận cả brief lẫn danh sách đường dẫn, nên một brief không tồn tại bị coi là danh sách.
- **Đã sửa:** thông báo có tên đã nhận, và brief có cờ riêng. Dòng kết quả ghi hai commit đã so, số file và brief đã dùng, để người đọc biết `0 violations` là so với cái gì.

#### HI-78. Không có gì để so mà vẫn báo `0 violations`

- **Loại:** tìm khi rà.
- **Hiện tượng:** các hướng dẫn bảo chạy lại kiểm tra trên `main` sau khi gộp. Làm đúng từng chữ thì cổng so `main` với chính nó và in `0 violations`.
- **Vì sao:** không có file nào khác nhau thì script coi là không có lỗi, giống HI-44.
- **Đã sửa:** dừng với mã 2 và nói rõ không có gì để so. Sau khi gộp, `--base` là commit của `main` trước lúc gộp.

### 2.2. `check_review.py` nhận bản duyệt sai

#### HI-05. Dòng kết luận chưa điền vẫn được tính là đạt

- **Loại:** tìm khi rà.
- **Hiện tượng:** `verdict: PASS | FAIL` được báo `valid` với `--require-pass`.
- **Vì sao:** script chỉ lấy từ đầu tiên. Mẫu có dấu `<...>` thì bị từ chối đúng, nhưng agent hay chép lại dạng liệt kê.
- **Đã sửa:** từ chối khi dòng `verdict:` còn liệt kê các lựa chọn, hoặc khi bản duyệt có hai dòng `verdict:` trái nhau.

#### HI-06. Chỉ so 7 ký tự đầu của SHA

- **Loại:** tìm khi rà.
- **Hiện tượng:** hai SHA dài 40 ký tự, chỉ giống nhau 7 ký tự đầu, được coi là một.
- **Đã sửa:** so hết phần đã ghi của cả hai SHA.

#### HI-07. Kết luận đạt trong khi vẫn liệt kê Blocker

- **Loại:** tìm khi rà.
- **Vì sao:** script chỉ đếm Blocker để đòi `class:`, không đối chiếu với kết luận.
- **Đã sửa:** đạt mà còn Blocker thì báo lỗi, kèm số dòng.

#### HI-08. Mã phiên, liên kết `file:///` và đường dẫn máy không bị chặn

- **Loại:** đã gặp nhiều lần. `agy` ghi mã phiên vào đầu bản duyệt; mỗi lần đều phải nhớ xóa tay trước khi commit vào kho công khai.
- **Vì sao:** việc xóa chỉ được nhắc bằng lời.
- **Đã sửa:** báo lỗi kèm số dòng khi gặp `file:///`, thư mục người dùng (Windows, WSL, macOS; Linux thì khi có đường dẫn phía sau tên, vì `/home/<chữ>` cũng là địa chỉ web) hoặc một mã UUID. Nội dung dòng đó không được in lại.

#### HI-54. Thẻ `class:` viết giữa dòng không được đọc

- **Loại:** đã gặp. 39 trong 66 bản duyệt có thẻ, tổng cộng 99 thẻ; các script đọc được 0.
- **Hiện tượng:** dòng `` - `src/a.py:3`, class: `spec`. Sai. `` bị coi là không có thẻ. Báo cáo ratchet in danh sách rỗng, trông y như một đợt không có lỗi lặp lại.
- **Vì sao:** script đòi `class:` đứng đầu dòng. Quy tắc thì viết "từng Blocker kèm `file:line`, `class:`, hậu quả", đọc tự nhiên là viết chung một dòng, và không có mẫu nào để chép.
- **Đã sửa:** trong một phát hiện (dòng có `file:line`, hoặc nằm trong một Blocker), thẻ được đọc ở bất kỳ đâu trên dòng. Chữ "class:" trong câu văn thường không được đếm. Báo cáo ratchet nêu tên các bản không đạt mà nó không đọc được thẻ, để không ai hiểu nhầm con số 0.
- **Còn mở:** `agm` vẫn chỉ đọc thẻ đầu dòng.

#### HI-55. "Blocker: không có" bị đếm là một Blocker

- **Loại:** đã gặp ở 12 bản duyệt.
- **Hiện tượng:** dưới tiêu đề `## Blocker` ghi "Không có.", hoặc một dòng `- Blocker: không có`. Script đòi một thẻ `class:` cho lỗi không tồn tại.
- **Vì sao:** riêng tiêu đề, và mọi mục bắt đầu bằng "Blocker", đều được đếm là một Blocker.
- **Đã sửa:** đếm các mục bên dưới tiêu đề, không đếm tiêu đề. Mục chỉ ghi "không có", "không còn" hoặc "none" thì bỏ qua. Câu tóm tắt như "Blockers 1–2 đã sửa" cũng không bị đếm.
- **Còn mở:** `agm` vẫn đếm tiêu đề, nên khi không có lỗi chặn thì bỏ hẳn mục Blocker.

#### HI-56. Danh sách `class:` không có chỗ cho lỗi tính toán

- **Loại:** đã gặp. 99 thẻ mang 91 tên khác nhau; không tên nào nằm trong 13 tên được phép. Riêng sai số của số thực có 17 phát hiện dưới 16 tên.
- **Vì sao:** 8 trong 13 tên là lỗi vệ sinh mã. Lỗi số liệu chỉ còn `spec` hoặc `other`, nên người duyệt tự đặt tên. Ngưỡng "lặp từ 2 lần" vì thế gần như không bao giờ đạt, dù cùng một loại lỗi đã gặp 17 lần.
- **Đã sửa:** thêm bốn tên: `numeric-precision`, `data-contract` (đơn vị, tọa độ, lịch), `stale-cache`, `resource-bound`. Tên lạ bị `check_review.py` từ chối, và báo cáo ratchet đánh dấu `[UNKNOWN NAME]`.
- **Còn mở:** `agm` chưa biết bốn tên này.

### 2.3. Vòng cải tiến thiếu số liệu

#### HI-09. Đa số bản duyệt không đạt không có `class:`

- **Loại:** đã gặp. Trong 13 bản duyệt không đạt của dự án nguồn, 9 bản không có thẻ. Cả 9 bản viết trước khi dự án nhận bản v4.2; 4 bản viết sau đều có thẻ.
- **Vì sao:** script chỉ đòi thẻ khi nhận ra mục Blocker đúng định dạng. Ghi `Major: ...` thì không bị đòi.
- **Đã sửa:** bản không đạt phải có ít nhất một thẻ. Bản duyệt cũ không ai sửa nữa, nên báo cáo ratchet chỉ nêu tên chúng.

#### HI-10. Số vòng làm lại luôn bằng 0

- **Loại:** đã gặp. 13 file nhật ký có nói tới "rework", báo cáo ratchet vẫn ghi `rework_rounds=0`.
- **Vì sao:** script chỉ nhận dòng riêng `rework: <số>`, còn agent viết "rework 1" trong tiêu đề. Thẻ `friction:` cũng có hai lỗ hổng: ghi hai tên trên một dòng thì chỉ đếm tên đầu, và tên lạ vẫn được đếm mà không cảnh báo.
- **Đã sửa:** `check_notes.py` đòi dòng `rework: <số>` khi có tiêu đề nói về rework, và từ chối tên `friction:` ngoài danh sách. Một dòng `friction:` nay nhận nhiều tên, cách nhau bằng dấu phẩy.

#### HI-57. Lượt chạy hỏng có được ghi, nhưng ghi vào chỗ không ai đọc

- **Loại:** đã gặp. Ngày 2026-12-22, cả 8 lượt `codex-impl` đều bị từ chối quyền và đều có dòng `friction:`, nhưng trong `friction.log` cạnh file báo cáo. `ratchet_report.py --logs .agents/log` không thấy dòng nào.
- **Vì sao:** `wsl_agent.sh` chỉ ghi vào `.agents/log/` khi có một trong hai biến môi trường. Thiếu cả hai thì nó ghi ra chỗ khác mà không nói. Hai chế độ chỉ đọc không ghi gì: hết lượt dùng và bị từ chối model đều chỉ hiện `FAIL exit=1`.
- **Đã sửa:** script lấy `task_id:` trong brief, hoặc tên file brief, để tìm đúng nhật ký, và luôn in ra nơi đã ghi. Mọi chế độ đều ghi, kèm nguyên nhân như `codex-usage-limit`, `codex-model-refused` hay `agy-tool-denied`. Danh sách đầy đủ ở [CODEX-ENGINEERING §8](CODEX-ENGINEERING.md#8-known-codex-exec-errors-on-wsl-ubuntu-d).

#### HI-58. Không cổng nào gọi `check_brief.py` và `check_review.py`

- **Loại:** đã gặp. 24 trong 33 brief và cả 66 bản duyệt không đạt script; suốt năm ngày không ai biết.
- **Vì sao:** `AGENTS.md` là file duy nhất mọi phiên đều nạp, mà mẫu của nó không nêu hai script này. README cũng không nói phải chép chúng vào dự án.
- **Đã sửa:** `release_gate.py` gọi cả hai. Mẫu [templates/AGENTS.md](../templates/AGENTS.md) có một dòng về chúng, README có lệnh chép.

### 2.4. Báo nhầm và tự mâu thuẫn

#### HI-11. Bộ harness không đạt cổng của chính nó

- **Loại:** đã gặp. Mỗi lần chép harness sang dự án, cổng báo lỗi ở file chép: 30 lỗi trong lần đồng bộ 2026-12-24.
- **Vì sao:** đây không phải báo nhầm. Quy tắc ra đời sau những file đó, và không có test nào chạy cổng trên chính harness.
- **Hậu quả:** dự án phải ghi chú "30 lỗi này bỏ qua được", nên lỗi mới dễ lẫn vào đó; xem HI-20.
- **Đã sửa:** sửa từng file, và thêm `test_own_code.py`: chạy cổng trên mọi file Python của harness, kết quả phải là 0.

#### HI-12. Commit gộp bị báo sai tiền tố

- **Loại:** đã gặp ngày 2026-12-24, sau khi gộp vào `main`.
- **Vì sao:** script đọc cả commit gộp, mà git tự viết tiêu đề `Merge ...` cho chúng.
- **Đã sửa:** bỏ qua commit gộp; các commit bên trong vẫn được kiểm đủ. Nhánh tích hợp chứa commit của nhiều đợt thì dùng phần tiền tố chung, ví dụ `slice-`.

#### HI-13. Đường dẫn cá nhân trong `scripts/agm_run.sh`

- **Loại:** đã gặp. Dự án nguồn phải giữ một bản khác với bản gốc chỉ vì dòng này.
- **Vì sao:** giá trị mặc định là đường dẫn trong thư mục người dùng của một máy. `lint_harness.py` chỉ đọc file `.md` nên không thấy.
- **Đã sửa:** tìm `agm.exe` trong `PATH`. Mã lint `SEC002` tìm thư mục của một người trong mọi file văn bản. Bản cũ vẫn còn trong lịch sử git.

#### HI-14. `HANDOFF.md` bắt buộc nhưng không ai biết là nó thiếu

- **Loại:** đã gặp. Dự án nguồn nhận bản v4.2 ngày 2026-12-24; tới 2026-12-26 vẫn chưa có file này. Phiên sau phải dựa vào ghi nhớ riêng của một agent, thứ agent khác không đọc được.
- **Vì sao:** quy tắc chỉ nằm trong văn bản. Một phiên bị nén ngữ cảnh vẫn chạy tiếp nên không có lúc nào nhắc viết bàn giao.
- **Đã sửa:** `check_notes.py` kiểm file này: không quá 30 dòng, có ngày, và có SHA của một commit cùng mã với `main`. `release_gate.py` gọi nó, và báo lỗi khi thiếu file.

#### HI-15. `files_allowed` nhận mẫu `src/**` nhưng cổng lại từ chối

- **Loại:** đã gặp với `thư-mục/*`; cổng báo lỗi ở mọi file trong đó.
- **Vì sao:** `check_brief.py` chỉ kiểm trường không rỗng, còn cổng so đúng từng chữ.
- **Đã sửa:** `check_brief.py` từ chối `*` và `thư-mục/`. Liệt kê từng file: mẫu rộng làm mất tác dụng của `GUARD004`.

#### HI-16. `try/finally` trong test cũng bị cấm

- **Loại:** tìm khi rà.
- **Vì sao:** `GUARD006` chặn mọi khối `try`, trong khi `GUARD007` cho qua khối không có `except`.
- **Đã sửa:** cho phép. Khối chỉ có `finally` không giấu lỗi, ngoại lệ vẫn đi ra ngoài.

#### HI-79. Test của harness trượt khi máy bận

- **Loại:** đã gặp ngày 2026-12-26. 4 trong 188 test báo lỗi khi máy đang tải 99%. Chạy lại đúng các test đó, trên cùng những file đó, thì đạt hết.
- **Vì sao:** mỗi lệnh git chỉ có tối đa 20 giây. Cả bốn lỗi là `TimeoutExpired` ở lệnh dựng kho tạm, chưa tới phần cần kiểm.
- **Đã sửa:** giới hạn 120 giây; mỗi test chép một kho mẫu thay vì gọi lại git từ đầu. Giới hạn chỉ để chặn lệnh bị treo, không để đo tốc độ. Nếu còn gặp `TimeoutExpired`, chạy lại riêng test đó với ít tiến trình hơn; lỗi khác thì tìm nguyên nhân (HI-41).

### 2.5. Quy tắc của harness trái với hộp cát của Codex

#### HI-59. Codex không ghi được nhật ký mà harness bắt ghi

- **Loại:** đã gặp. 8 trong 8 lượt `codex-impl` ngày 2026-12-22 kết thúc `INCOMPLETE`, dù phần mã đã xong.
- **Vì sao:** có hai nguyên nhân.
  - Hồ sơ quyền `secrets` kế thừa `:workspace`, mà hồ sơ này giữ `.git`, `.agents`, `.codex` và `.aws` chỉ đọc ([tài liệu Codex](https://learn.chatgpt.com/docs/permissions.md)). Harness lại yêu cầu ghi `.agents/log/<ID>.md`.
  - `basedpyright` chạy `python` để tìm thư viện. Hộp cát chặn (`EPERM`), Codex xin quyền và không có ai trả lời.
- **Đã sửa:** `codex_profiles.py` mở riêng `.agents/log/` để ghi. `.agents/tasks/` và `.git` vẫn chỉ đọc, nên Codex không tự sửa được brief (HI-50), và điều phối viên commit thay Codex. Lệnh `check` của script thử cả hai điều này.
- **Cần làm trên từng máy:** chạy lại `codex_profiles.py install` trong WSL ([README](../README.md#codex-permission-profiles-wsl)). Tạo sẵn `<worktree>/.agents/log`, vì Codex không tạo được thư mục đó. Với `basedpyright`, dùng cấu hình tạm ở [CODEX-ENGINEERING §8](CODEX-ENGINEERING.md#8-known-codex-exec-errors-on-wsl-ubuntu-d).

### 2.6. Tìm thêm trong lúc sửa

Tái hiện được trong kho tạm, trừ HI-88 là đã gặp. Mục nào cũng có test.

| Mục | Hiện tượng | Vì sao | Nay |
|---|---|---|---|
| HI-80 | File có dấu cách, dấu nháy hoặc dấu tab trong tên không được đọc | Git thêm dấu tab vào sau tên, hoặc đặt tên trong ngoặc kép | Đọc đúng mọi kiểu tên |
| HI-81 | Dòng `*.py -diff` trong `.gitattributes`, hoặc một byte NUL, giấu cả file | Git không in nội dung file mà nó coi là nhị phân | Luôn đọc ở dạng chữ |
| HI-82 | `diff.noprefix` hay `diff.dstPrefix` trong cấu hình git của người dùng giấu mọi file | Script chờ tên file bắt đầu bằng `b/` | Dùng `git diff-tree`, lệnh này không theo các cấu hình đó |
| HI-83 | Đổi tên `a.txt` thành `a.py`, hoặc `a.rs` thành `a.ts`, giấu các lệnh tắt lint có sẵn trong file | Với git, file đổi tên không có dòng mới | Đổi sang ngôn ngữ khác thì coi là file mới |
| HI-84 | `main` đổi cấu hình sau khi tách nhánh, nhánh không sửa gì cũng bị báo lỗi | Script so với đầu nhánh `main` | So từ commit chung của hai nhánh |
| HI-85 | Đổi `pytest.ini`, `.flake8`, `tox.ini`, `setup.cfg`, một script kiểm tra như `check_review.py`, hay thêm một `pyproject.toml` trong thư mục con, mà không bị chặn | Danh sách file cấu hình thiếu; `ruff` lại theo file gần nhất | Thêm vào danh sách |
| HI-86 | Ký tự sang trang hoặc dấu BOM làm script tìm `# boundary:` ở sai dòng | `splitlines()` cắt ở nhiều ký tự hơn cách Python đếm dòng | Tách dòng như Python |
| HI-87 | Submodule có `ignore = all` được đổi mà không ai thấy | Git bỏ qua submodule đó khi so | So cả submodule |
| HI-88 | Tiếng Việt in ra thành `\u1ea1`, hoặc script dừng với `'charmap' codec can't encode` | Trên Windows, đầu ra bị chuyển hướng không dùng UTF-8. Test không thấy, vì chính test đặt sẵn `PYTHONIOENCODING` | Script tự chọn UTF-8; test chạy với mã mặc định của máy |
| HI-89 | Tên `win-dpapi` mà hướng dẫn bảo ghi tay lại bị coi là lạ | Danh sách tên nằm ở hai nơi | Nhận mọi tên bắt đầu bằng `codex-`, `agy-`, `win-` |
| HI-90 | Bản duyệt vẫn `valid` dù mã đã đổi sau khi duyệt | Script không biết commit nào sắp được gộp | `--head <commit>`: trừ ghi chú của đội (HI-110), commit đó phải giống hệt commit đã duyệt |

### 2.7. Tìm thêm khi một model khác duyệt

Bản sửa của các mục trên được duyệt chéo ba vòng, mỗi vòng hai lượt đọc, và lượt nào cũng trả `CHƯA ĐẠT`. Gemini đọc cả ba vòng; Codex đọc thêm ở vòng ba, và thấy hai lỗi mà Gemini không thấy:

- vòng một: HI-91 đến HI-104;
- vòng hai: HI-112 đến HI-116;
- vòng ba: HI-117 và những ca còn sót của HI-91, HI-98.

HI-105 đến HI-111, HI-118, HI-119 và HI-123 không do lượt duyệt nào tìm ra. Chúng lộ ra khi làm theo từng bước của README trong kho tạm, khi thử với công cụ thật và trong dự án thật, khi tìm những dòng chưa test nào chạy tới, và khi tự đọc lại script. HI-120 đến HI-122 do Gemini thấy trong hai vòng duyệt lần đầu đem các script này vào một dự án thật. Mỗi mục dưới đây được tái hiện trước khi sửa.

Quy trình chỉ cho hai vòng không đạt, nên sau vòng ba không duyệt tiếp. Vì vậy bản sửa sau vòng ba **mới chỉ được kiểm bằng test**, chưa model nào khác đọc.

| Mục | Hiện tượng | Vì sao | Nay |
|---|---|---|---|
| HI-91 | Symlink `src/a.py` trỏ tới một file `.txt`, hoặc cả thư mục `.cargo`, `.github` là một symlink hay submodule, thì qua được mọi kiểm tra | Commit chỉ giữ tên đích của symlink và số hiệu của submodule; không gì ở đây đọc các file phía sau | `GUARD002`: mọi symlink và submodule, mới hay vừa đổi, cần được duyệt theo tên. Bảy kho đã xem chưa từng có cái nào, nên luật này không gây phiền |
| HI-92 | File cấu hình **mới** (`setup.cfg`, `Cargo.toml`, `pyproject.toml` ở gốc) nới được luật của file đã có | Script coi file mới là chuyện riêng của một gói mới | So với file rỗng. Chỉ miễn cho `scripts` của `package.json` mới và `[lints] workspace = true` |
| HI-93 | `Ruff.toml` hay `.agents/Memory/Published/` không bị chặn, trong khi Windows mở chúng như tên viết thường | Script phân biệt chữ hoa | Không phân biệt |
| HI-94 | `import contextlib as c` rồi `c.suppress(...)` không bị thấy | Script tìm đúng chữ `contextlib.suppress` | Đọc cả tên đặt lại khi import |
| HI-95 | Thêm một tên vào danh sách `#[allow(` viết nhiều dòng thì không bị thấy; một dự án Rust có 15 danh sách như vậy | Diff chỉ có dòng mới, mà riêng dòng đó không cho biết nó tắt luật | Đọc cả file, và xem dòng mới có nằm trong một chỗ tắt luật không |
| HI-96 | `release_gate.py`, `check_push.py`, `build_review.py` bỏ qua submodule có `ignore = all` | HI-87 chỉ được sửa ở một script | Sửa ở mọi script |
| HI-97 | `--allow-unreviewed ""` cho qua mọi commit chưa duyệt, ví dụ khi biến trong shell bị rỗng | Commit nào cũng bắt đầu bằng chuỗi rỗng | Phải ghi ít nhất 7 ký tự và khớp đúng một commit |
| HI-98 | Push từ WSL không thấy thư mục người dùng của Windows, và ngược lại. Các kiểu `/C/Users/…`, `\\wsl.localhost\…\home\…` và tên như `me.tran` cũng lọt | Script chỉ tìm tên tài khoản đang chạy nó. Ba script lại có ba mẫu tìm khác nhau; vá từng ca qua ba vòng duyệt mà vẫn còn sót (HI-62) | Một bảng các kiểu viết dùng chung cho test của cả ba script, và hai dòng mẫu giống hệt nhau trong cả ba. Tìm thư mục của bất kỳ ai, trừ tên trong ví dụ và tài khoản của máy CI |
| HI-99 | `--check ".venv\Scripts\pytest.exe -q"` báo không có chương trình `.venvScriptspytest.exe` | `shlex.split` coi `\` là ký tự thoát | Giữ nguyên `\` |
| HI-100 | Câu giới thiệu trước `### 1.` bị đếm là một Blocker không có thẻ. Ngược lại, Blocker viết thành một đoạn văn bị mất khi mục sau ghi `- Blocker: none` | Trạng thái "đoạn mở đầu" không được xóa đúng lúc | Xóa ở mọi tiêu đề |
| HI-101 | `build_review.py` chết khi tên file có dấu nháy, và dừng khi nhánh cập nhật một submodule | Tên lấy từ tiêu đề diff; submodule không có nội dung để chép | Đọc đúng tên; submodule và symlink được nêu trong `VERSION.txt` |
| HI-102 | Hai kho và worktree: `build_review.py` chỉ tìm thấy nhật ký hoặc brief, không bao giờ cả hai | Nhật ký ở worktree, brief ở `.git/internal` | Tìm lần lượt ở commit, thư mục, `.git/internal`, và ghi rõ lấy từ đâu |
| HI-103 | Chốt tri thức theo đúng hướng dẫn thì cổng phát hành luôn đỏ | Nó gọi cổng như thể người chạy là một worker | Nêu tên các file đó là phần chưa kiểm, để người chạy tự xác nhận |
| HI-104 | Từ vòng duyệt 2, cổng luôn đỏ vì chính bản duyệt vòng 1 | Bản duyệt nằm chung chỗ với phần việc: chưa commit khi người dùng tự commit, hoặc trên nhánh vì `agm` đòi như vậy | `--worktree` bỏ qua phần chưa commit ở nơi reviewer ghi, và nói rõ điều đó. Bản duyệt đã commit thì cho qua từng file bằng `--allow-review <file>` |
| HI-105 | Brief không có `task_id:` thì cổng báo chính nhật ký của việc đó là ngoài phạm vi | Cổng lấy tên nhật ký từ trường này. 14 trong 25 brief có `files_allowed` của dự án thứ hai không có nó | Nhật ký mang tên của file brief |
| HI-106 | `basedpyright --writebaseline` hoặc `eslint --suppress-all` làm mọi lỗi biến mất, lệnh kiểm trả mã 0 | Hai công cụ ghi các lỗi được bỏ qua vào một file riêng, và cổng không biết hai tên file đó | `.basedpyright/baseline.json` và `eslint-suppressions.json` cần được duyệt như một thay đổi cấu hình |
| HI-107 | Cổng báo `Python 3.13 cannot read this file` ở một file không có lỗi | Dự án dùng Python 3.14 nhưng lệnh `python` của máy là 3.13. Với `target-version = "py314"`, `ruff format` đổi `except (A, B):` thành `except A, B:`, cách viết mà 3.13 không đọc được | Thông báo bảo chạy cổng bằng Python của dự án; cách gọi nằm ở [README, bước 1](../README.md#1-prerequisites) |
| HI-108 | Thêm một file `pytest.toml` **rỗng** thì mọi cấu hình pytest trong `pyproject.toml` hết tác dụng. Thêm `.cargo/config.toml` có `--cap-lints allow` thì `cargo clippy -- -D warnings` luôn trả mã 0 | Danh sách của cổng thiếu tên file: pytest từ bản 9, `coverage` và `pylint` nay có thêm file TOML riêng; `knip`, `import-linter`, `tach`, Playwright chưa từng có trong danh sách | Thêm các tên đó, và mục `knip`, `eslintIgnore` của `package.json` |
| HI-109 | `--head ""` và `--commit-prefix ""` cho qua mọi thứ; `check_review.py --head ""` in `valid` dù chưa so gì | Biến trong shell bị rỗng, và script coi giá trị rỗng như không có cờ. Cùng loại với HI-97 | Giá trị rỗng thì dừng với mã 2 |
| HI-110 | Mỗi lần điều phối viên ghi `BRANCHES.md` hoặc `.ua/` sau khi gộp, bản duyệt lại hết `valid` và cổng phát hành đòi duyệt commit đó. Một dự án có 150 commit như vậy | Script chỉ bỏ qua `.agents/` | Bỏ qua cả `.ua/` và `BRANCHES.md` ở thư mục gốc. File cùng tên ở thư mục khác vẫn phải được duyệt |
| HI-111 | Mã đăng nhập của Claude Code (`sk-ant-oat…`), của Codex (`eyJ…`), khóa OpenRouter và OpenCode không bị `check_push.py` và `SEC001` nhận ra | Danh sách chỉ có khóa API, trong khi harness dùng các công cụ này bằng tài khoản đăng nhập | Hai script nhận cùng một danh sách. Không tìm mọi chữ bắt đầu bằng `sk-`, vì `scikit-learn` dùng nó làm tên lớp trong trang HTML |
| HI-112 | `**verdict:** ĐẠT` và `- **class:** spec` không được đọc: bản duyệt bị báo thiếu kết luận, còn thẻ thì không được đếm | Dấu hai chấm nằm trong phần in đậm, nên sau `**` còn một dấu cách mà mẫu tìm không chờ | Nhận mọi cách in đậm quanh dấu hai chấm |
| HI-113 | Trên máy CI của GitHub, `check_push.py` chặn mọi push có nhắc tới thư mục của tài khoản `runner`. Tài khoản tên `page` thì bị chặn vì địa chỉ `app/home/page/` | Tên tài khoản đang chạy được tìm riêng: không theo danh sách tên ví dụ, không xét phần đứng trước | Tên đó theo cùng luật với tên của người khác. Test push bằng ba tài khoản như vậy |
| HI-114 | File, symlink hoặc submodule có tên **đúng bằng** một phần nội bộ, ví dụ `docs/plans`, vẫn push được | Script chỉ tìm những gì nằm **trong** thư mục đó | Chặn cả chính tên đó |
| HI-115 | `wsl_agent.sh` với đường dẫn tương đối: `agy` ghi câu trả lời vào thư mục brief hoặc hỏng, Codex tìm brief ở chỗ khác | Hai công cụ chạy trong thư mục brief hoặc worktree, nên cùng một tên chỉ sang chỗ khác | Đổi mọi đường dẫn thành đường dẫn đầy đủ trước khi chạy. Đường dẫn rỗng, do biến trong shell chưa đặt, thì dừng: nếu không, Codex sẽ được ghi vào chính thư mục của người gọi |
| HI-116 | Làm đúng bảng lệnh của cách hai kho thì `release_gate.py` báo thiếu nhật ký | Bảng ghi bước chép nhật ký sau bước chạy cổng | Chép nhật ký ngay khi gộp nhánh. Đã đi lại từng bước của bảng trong kho tạm |
| HI-117 | Chữ `# boundary: io` nằm trong một **chuỗi** cùng dòng với `contextlib.suppress` cũng được tính là chú thích | Script tìm chữ trên cả dòng | Chỉ đọc chú thích thật, bằng bộ tách từ của Python. Cách đọc cũ và mới cho cùng kết quả trên gần 7.000 file Python thật |
| HI-118 | Bản sao lưu `config.toml.bak-harness-*` cho mọi tài khoản trên máy đọc, trong khi `config.toml` chỉ cho chủ của nó | Script ghi nội dung ra một file mới, nên file mới có quyền mặc định | Chép cả quyền của file gốc. Lỗi chỉ lộ ra khi cài thật rồi xem quyền của file |
| HI-119 | Hai kho và người dùng tự commit: `--worktree` luôn dừng với mã 2, `The following paths are ignored by one of your .gitignore files` | `git add` báo lỗi khi phải loại trừ một thư mục mà Git vốn đã bỏ qua, và ở cách hai kho thì `.agents/` luôn bị bỏ qua. Ba lượt đi thử trước không có tổ hợp này | Thêm mọi file, rồi trả thư mục của reviewer về như ở `HEAD`. Tổ hợp này nay có test và có một lượt đi thử riêng |
| HI-120 | Một dòng ghi sai trong `check_push.toml` làm push đi qua mà không ai biết: thiếu ngoặc vuông, `docs\plans`, `./docs/plans`, `docs/plans/*`, đuôi địa chỉ thiếu `@`, `"\bACME\b"` trong ngoặc kép, chữ có dấu gõ kiểu tổ hợp | Dòng đó không khớp với thứ gì, hoặc khớp với mọi địa chỉ, mà script chỉ kiểm tên mục. Vòng duyệt đầu thấy hai ca, vòng sau thấy thêm hơn mười, nên phải viết thành luật (HI-62) | Dòng nào không thể khớp với thứ nó được viết ra để chặn thì là lỗi, và lỗi thì không push gì. Đường dẫn phải đúng như Git viết và không vừa công khai vừa nội bộ; đuôi địa chỉ là `@` và tên miền; mẫu tìm không được có ký tự xóa lùi. Chữ có dấu ở cả hai phía được đưa về một kiểu |
| HI-121 | `--worktree` báo 0 lỗi, trong khi một file nội bộ đã được thêm bằng `git add --force` và sẽ vào commit kế tiếp | Cổng dựng danh sách file từ `HEAD` và từ thư mục. File đó chưa có trong `HEAD`, còn ở thư mục thì Git bỏ qua nó | Lấy từ index thật đúng những mục mà Git bỏ qua, rồi mới thêm thư mục như nó đang có. Không chép nguyên index thật, vì nó có thể mang cờ `assume-unchanged` giấu thay đổi; test giữ cả hai điều |
| HI-122 | Lệnh chạy cổng trong `AGENTS.md` của dự án thoát mã 2 vì thiếu `--base`; câu về `release_gate.py` thì thiếu `--check` | Mẫu chỉ ghi tên script, nên người chép phải tự ghép lệnh | Mẫu ghi đủ cả hai lệnh, và test so chúng với README và với script |
| HI-123 | `check_review.py` từ chối một bản duyệt vì chữ `/home/.../` trong đó; `check_push.py` cũng chặn chữ này. Ngược lại, `/home//<tên>/` lọt ở hai script | Mẫu cho Linux khác sáu kiểu kia: tên được bắt đầu bằng dấu chấm, và chỉ nhận một dấu gạch | Mọi kiểu theo cùng luật: tên bắt đầu bằng chữ, số hoặc gạch dưới, nhiều dấu gạch cũng được. Cả hai ca nằm trong bảng dùng chung cho test của cả ba script |

**Đã thử, không phải lỗi** (để lần duyệt sau khỏi nêu lại):

- `git rev-parse --git-path hooks/pre-push` có theo `core.hooksPath`; đã chạy với git 2.43 và 2.53.
- `basedpyright` không nhận `# basedpyright: ignore[...]`, nên cổng không cần tìm dòng đó.
- `check_review.py` đọc cả khối mã trong bản duyệt. Trong 337 bản duyệt thật không bản nào trích `verdict:` hay `## Blocker` trong khối mã, và nếu có thì script báo lỗi chứ không cho qua.
- `files_allowed: none` hợp lệ: việc đó chỉ được ghi nhật ký của chính nó.
- Một thư mục tên `BRANCHES.md/` được coi là ghi chú của điều phối viên. File trong đó vẫn phải có tên trong `files_allowed`, nếu không cổng báo `GUARD004`.
- Dòng `let _ = x;` ở ngay dòng đầu của một file Rust có dấu BOM thì cổng không thấy, nhưng Rust không cho `let` đứng ngoài hàm.
- Tên luật thêm vào sau `reason = "xem f()"` trong `#[expect(...)]` thì cổng không thấy, nhưng `rustc` báo lỗi: `reason` phải đứng cuối.
- `--worktree` xét thư mục như nó đang có, không xét index. File đã `git add` rồi xóa khỏi thư mục, hoặc submodule chưa có thư mục, thì không thấy ở đây. Nếu chúng vẫn vào commit, `release_gate.py` báo commit khác bản đã duyệt.
- `check_push.py` cho qua `Users/<tên>/x` và `home/<tên>/x` khi không có gì đứng trước, vì địa chỉ web và thư mục của dự án cũng viết như vậy (HI-113). Muốn chặn tên tài khoản của mình ở mọi dạng thì ghi nó vào `private_words`; file mẫu có ví dụ.
- `check_push.toml` có hai chỗ chặn nhiều hơn cần thiết, không để lọt gì. Đuôi trong `public_addresses` được so đúng từng chữ, nên `@EXAMPLE.ORG` không nhận `dev@example.org`: hãy ghi đúng như `git log` hiện ra. Phần có dấu `[` trong tên, như `release[old]`, thì không khai được.
- `wsl_agent.sh` tạo thư mục chứa file kết quả nếu chưa có. Đường dẫn đó do người gọi ghi ra, nên đây là điều họ muốn. Thư mục nhật ký thì khác: script không bao giờ tự tạo nó trong dự án.

## 3. Lỗi trong cách làm việc

### HI-20. Push khi cổng đang báo lỗi

- **Loại:** đã gặp ngày 2026-12-25. Cổng in 16 lỗi, lệnh `git push` ngay sau đó vẫn chạy. Kiểm lại thì cả 16 lỗi đều thuộc nhóm HI-11, nhưng việc đó chỉ biết được **sau** khi đã push.
- **Vì sao:** có hai nguyên nhân cộng lại. Lệnh kiểm được nối `| tail -3`, nên mã thoát là của `tail`, luôn bằng 0. Điều kiện trước `git push` lại chỉ xét thư mục có sạch hay không.
- **Đã sửa:** `release_gate.py` chạy lần lượt mọi cổng, in `PASS`, `FAIL` hoặc `NOT CHECKED` cho từng bước, và chỉ trả mã 0 khi không bước nào hỏng. Các lệnh kiểm không chạy qua shell, nên `| tail` không giấu được mã lỗi. Script không bao giờ push: đó là lệnh riêng, sau khi đã đọc kết quả. Cách gọi ở [README, bước 4](../README.md#4-standard-task-loop).
- **Quy tắc ngắn cho agent:** không nối lệnh kiểm với `| tail`, `| head` hay `;` rồi mới tới một lệnh không thể hoàn tác.

### HI-21. Báo một lỗi không có thật

- **Loại:** đã gặp ngày 2026-12-25. Agent đọc mã nguồn của một chương trình ngoài, thấy một định dạng in khác thường và báo người dùng rằng thư viện sẽ đọc sai. Thực ra nhánh lệnh đó không bao giờ chạy. Phải viết đính chính vào nhật ký và báo cáo.
- **Vì sao:** một đoạn mã tồn tại được coi là bằng chứng nó được dùng. Người viết không lần ngược điều kiện dẫn tới đoạn đó.
- **Cách làm:** mỗi phát hiện nên ghi `evidence: reproduced | traced | suspected`. Chỉ `reproduced` (có lệnh chạy lại) và `traced` (đã lần đủ điều kiện từ đầu vào) mới được gọi là lỗi. `check_review.py` từ chối Blocker ghi `suspected`; không ghi dòng này thì vẫn được qua.
- **Dự án thứ hai:** reviewer cũng báo nhầm. Một nhận xét trái với công thức trong tài liệu gốc; làm theo thì mã đang đúng thành sai. Chạy lại từng phát hiện trước khi sửa. Khi duyệt sổ này lần đầu, hai lượt nêu 31 phát hiện; chạy lại thì bốn ý không đúng, phần còn lại đều đúng. Ba vòng duyệt các bản sửa script sau đó thì ngược lại: gần như ý nào cũng đúng, chỉ vài ý không nhận.

### HI-22. Bản duyệt chạy trên file rỗng

- **Loại:** đã gặp ngày 2026-12-25. Lệnh chuyển mã `iconv` không có trên máy nên các file nguồn tham chiếu trong thư mục duyệt đều rỗng. Reviewer vẫn làm việc.
- **Vì sao:** thư mục duyệt được dựng bằng lệnh rời, không có bước kiểm đầu ra. Reviewer chỉ đọc file nên không biết file đáng lẽ có gì.
- **Đã sửa:** `build_review.py` dựng thư mục duyệt từ đúng commit cần duyệt. `VERSION.txt` ghi SHA, tên và kích thước từng file, và những gì không có ở đó. Diff được cắt thành phần dưới 30 KB, vì một reviewer đã không đọc được file 79 KB. File gọi tên bằng `--also` mà thiếu hoặc rỗng thì script dừng.

### HI-23. Một vòng đạt chưa đủ khi mã còn đổi

- **Loại:** đã gặp ngày 2026-12-25. Vòng 1 đạt, sau đó sửa vài điểm nhỏ. Vòng 2 tìm ra một Blocker mà vòng 1 bỏ sót: kết quả bị đổi dấu khi khoảng giá trị viết ngược.
- **Vì sao nên giữ quy tắc này:** yêu cầu "đổi file ngoài `.agents/` thì duyệt lại SHA mới" đã bắt được lỗi thật. Không nên nới để tiết kiệm lượt duyệt. Nay `check_review.py --head` và `release_gate.py` tự kiểm điều này (HI-90).
- **Gợi ý cho brief duyệt mã tính toán:** thử dấu âm, khoảng viết ngược, số 0, giá trị thiếu, đơn vị, và số nằm đúng ngưỡng.

### HI-24. Số liệu ghi tay trong tài liệu bị cũ

- **Loại:** đã gặp. `AGENTS.md` và README của dự án nguồn ghi 833 test đạt, trong khi `main` đã có 960.
- **Vì sao:** con số nằm ở nhiều nơi, mỗi đợt gộp chỉ cập nhật nhật ký.
- **Cách làm:** số test chỉ ghi trong nhật ký của từng đợt và một dòng trong `HANDOFF.md`. Các tài liệu khác ghi lệnh chạy, không ghi số.

### HI-60. Phần nội bộ nằm chung kho với mã, rồi kho được công khai

- **Loại:** đã gặp. Qua ba cách làm trong bốn ngày (2026-12-23 đến 2026-12-26) mới đưa được dự án lên GitHub đúng ý người dùng.
- **Hiện tượng:** `.agents/`, báo cáo và bản thiết kế được commit chung với mã từ ngày đầu. Lần lượt đã dùng: một bản chép đã lọc ở thư mục khác, rồi một lệnh riêng để đẩy. Người dùng muốn dùng `git` như bình thường; `git push` bị từ chối và git gợi ý `git pull`. Lệnh pull đó nối hai lịch sử không chung gốc. Thử trên bản sao: chỉ cần commit và push thêm một lần là 219 file nội bộ cùng 218 commit cũ lên kho công khai.
- **Vì sao:** git đẩy lịch sử, không đẩy thư mục. Xóa file ở commit cuối không lấy nó ra khỏi các commit trước. Hướng dẫn gắn harness không hỏi kho có công khai không.
- **Đã sửa:** hai kho trong một thư mục. `.git` là kho công khai, dùng lệnh git bình thường. `.git/internal` giữ phần nội bộ và không có remote. Hook `pre-push` gọi `check_push.py`: push dừng khi có đường dẫn ngoài danh sách công khai, tên riêng, khóa, địa chỉ thư riêng, thư mục người dùng, hoặc file không đọc được dạng chữ. Lệnh dựng, các bước thay đổi và những cái bẫy nằm ở [TWO-REPOSITORIES.md](TWO-REPOSITORIES.md).

### HI-61. Những câu không hỏi khi bắt đầu

- **Loại:** đã gặp.
- **Hiện tượng:** sau 19 đợt làm quanh file cấu hình YAML, người dùng mới cho biết họ chỉ dùng Python API. Một bộ đọc cho định dạng riêng của một phần mềm được viết, duyệt rồi bỏ trong cùng ngày. Ai commit và ai push cũng chỉ rõ sau khi đã làm sai.
- **Vì sao:** harness hỏi kỹ về vai trò và model, không hỏi người dùng sẽ dùng kết quả bằng cách nào.
- **Cách khắc phục:** năm câu hỏi ở [README, bước 2](../README.md#2-ask-the-user-first). Ghi câu trả lời vào `AGENTS.md` và `decisions.md` của dự án.

### HI-62. Vá nhiều lần ở cùng một chỗ

- **Loại:** đã gặp ở ba đợt. Một đợt về khớp tọa độ qua sáu vòng duyệt: 40 phát hiện, 25 bản sửa, trong đó hai lỗi do chính bản sửa trước gây ra. Ở đợt khác, một phép so ngưỡng bị báo lỗi bốn vòng liên tiếp.
- **Vì sao:** mỗi bản vá chỉ trả lời đúng ca vừa bị nêu. Khi luật chưa được viết thành lời, reviewer luôn tìm được ca kế tiếp. Quy tắc "tối đa 2 vòng không đạt" có trong văn bản, và `check_review.py` báo vượt ở 19 bản duyệt, nhưng không ai chạy nó (HI-58).
- **Cách khắc phục:** phát hiện **thứ hai** ở cùng một chỗ là lúc ngừng vá. Viết luật thành lời, kể cả sai số cho phép; liệt kê mọi ca; so với đáp án biết trước. Hai vòng lặp dài nhất dừng hẳn sau khi so 15.800 cặp và 9.424 file sinh ngẫu nhiên theo cách đó.

### HI-63. Trạng thái đổi giữa hai lượt

- **Loại:** đã gặp. Ngày 2026-12-23, giữa hai lượt của điều phối viên, hai nhánh đã được gộp và một worktree đã bị xóa. Sáng 2026-12-26, hai phiên cùng được giao viết sổ lỗi này.
- **Vì sao:** người dùng có thể duyệt việc ở terminal của phiên khác, và phiên đó làm ngay. Bản tóm tắt sau khi nén ngữ cảnh vẫn mô tả trạng thái cũ.
- **Cách làm:** đầu mỗi lượt, và ngay trước khi ghi vào kho dùng chung, chạy `git status -sb`, `git log --oneline -3`, `git worktree list` và `agm ps`. Thấy thay đổi lạ thì hỏi phiên kia, không ghi đè.

## 4. Lỗi của công cụ ngoài, chưa có trong hướng dẫn

Khi cập nhật, chuyển các mục này vào [WINDOWS-AGENT-RUNTIME.md](WINDOWS-AGENT-RUNTIME.md) rồi xóa ở đây.

| Mục | Công cụ | Hiện tượng | Vì sao | Cách làm đã chạy được |
|---|---|---|---|---|
| HI-30 | Copilot 1.0.129 | Từ chối `git log -1 --format="..."` dù đã cho phép `shell(git log)` | Chưa rõ; không tìm được tài liệu | Kiểm SHA bằng `git rev-parse` |
| HI-31 | Copilot | Chọn tên model nào cũng báo không có | Tùy tài khoản: tài khoản đã thử chỉ có `auto` | `--model auto`, và ghi tên model thật mà nó báo lại vào bản duyệt |
| HI-32 | Copilot, PowerShell | `HEAD^{tree}` không có dấu nháy bị hiểu sai | Ngoặc nhọn là cú pháp của PowerShell | Viết `'HEAD^{tree}'` trong task |
| HI-33 | `agy` trên WSL cài bằng snap | Không đọc được thư mục duyệt trong `/tmp` | Snap có `/tmp` riêng | Đặt thư mục duyệt trong `$HOME`, hoặc dùng `agy` trên Windows |
| HI-34 | `agy` trên Windows | `git branch -d` báo "Permission denied", gặp hai lần | Có vẻ do hộp cát của `agy`: quyền file bình thường và cùng lệnh đó chạy được ở terminal khác | Người điều phối tự chạy `git branch -d` sau khi `git merge-base --is-ancestor` xác nhận đã gộp |
| HI-35 | `agy` trên Windows | Xóa worktree xong vẫn còn mục trong `.git/worktrees` | Git trong hộp cát báo "Invalid argument" khi xóa thư mục đó | Chạy `git worktree prune -v` ở terminal thường |
| HI-36 | OpenCode | Worker dừng vì không tải được `verification-before-completion` | Skill không được cài ở OpenCode của máy đó | Chạy `agm skills ls` trước khi giao; nếu thiếu thì bỏ skill đó khỏi `skills:` và ghi lệnh kiểm cụ thể vào `verify:` |
| HI-37 | Codex trên PowerShell | `codex exec` treo | Chờ dữ liệu từ stdin | `$null \| codex exec ...`; bản cho Bash đã có trong [CODEX-ENGINEERING.md](CODEX-ENGINEERING.md) |

**Đã chuyển vào hướng dẫn ngày 2026-12-26** (dự án thứ hai). Vì sao và cách làm nằm ở cột cuối.

| Mục | Hiện tượng | Xem ở |
|---|---|---|
| HI-64 | `basedpyright` trong hộp cát của Codex báo không tìm thấy thư viện đã cài | [CODEX-ENGINEERING §8](CODEX-ENGINEERING.md#8-known-codex-exec-errors-on-wsl-ubuntu-d) |
| HI-65 | Codex từ chối model, trong khi `agm quota` báo còn 100% | [CODEX-ENGINEERING §8](CODEX-ENGINEERING.md#8-known-codex-exec-errors-on-wsl-ubuntu-d) |
| HI-66 | Git trong WSL báo `unknown repository extension found: relativeworktrees` ở mọi lệnh, kể cả trong thư mục chính | [WINDOWS-AGENT-RUNTIME §15](WINDOWS-AGENT-RUNTIME.md#15-parallel-windows-and-wsl-lanes-win-and-wsl) |
| HI-67 | Git Bash báo `cannot change to '/d/...'` | [WINDOWS-AGENT-RUNTIME §15](WINDOWS-AGENT-RUNTIME.md#15-parallel-windows-and-wsl-lanes-win-and-wsl) |
| HI-68 | `agy` chạy ba phút, file kết quả 0 byte | [WINDOWS-AGENT-RUNTIME §4](WINDOWS-AGENT-RUNTIME.md#4-agy-in-headless-mode) |
| HI-69 | Vòng chờ một phiên khác xong việc không bao giờ dừng | [WINDOWS-AGENT-RUNTIME §2](WINDOWS-AGENT-RUNTIME.md#2-opencode-run-is-non-interactive) |
| HI-70 | Test trong worktree đạt, nhưng đã chạy mã của `main` | [WINDOWS-AGENT-RUNTIME §6](WINDOWS-AGENT-RUNTIME.md#6-parallel-branches-on-the-same-module) |
| HI-71 | Cùng một file test, lúc 47 giây, lúc khoảng 8 phút | [WINDOWS-AGENT-RUNTIME §6](WINDOWS-AGENT-RUNTIME.md#6-parallel-branches-on-the-same-module) |

## 5. Bài học về test

Các mục này đúng cho nhiều dự án; nên đưa vào phần Layer 3 của [VERIFICATION-LAYERS.md](VERIFICATION-LAYERS.md).

| Mục | Lỗi | Vì sao | Cách làm |
|---|---|---|---|
| HI-40 | Test đo giờ trượt khi máy bận | Test giả định bốn việc 0,6 giây sẽ chạy chồng nhau, nhưng tiến trình khởi động lệch nhau tới 5 giây | Cho các việc chờ nhau bằng tín hiệu, không so đồng hồ |
| HI-41 | Vội gọi một test trượt là "chập chờn" | Chạy lại thấy đạt không cho biết nguyên nhân | Chạy test đó trên mã cũ với giới hạn thời gian bị ép nhỏ; cùng lỗi thì mới kết luận là có sẵn |
| HI-42 | `match="layout"` đạt nhầm | Tên thư mục tạm của pytest chứa tên test, thông báo lỗi lại chứa đường dẫn đó | Không dùng từ có trong tên test làm `match=` |
| HI-43 | Test với chương trình giả không chứng minh được gì | Chương trình giả không ghi lại những file mà chương trình thật luôn ghi | Liệt kê file chương trình thật ghi ra, và cho bản giả ghi đủ |
| HI-44 | Script kiểm báo "đạt" dù chưa so gì | Không có dữ liệu để so được coi là không có lỗi | Không so được mục nào thì phải thoát với mã lỗi |
| HI-45 | Giá trị mong đợi lấy từ chính mã đang kiểm | Sai cột ở cả hai nơi thì test vẫn đạt | Lấy giá trị mong đợi từ chương trình tạo ra file |
| HI-46 | Mất dòng khi nhiều tiến trình ghi chung một file | Trên Windows, ghi nối có bộ đệm từ hai luồng làm mất 54 trên 1.000 dòng | Mỗi tiến trình ghi một file, gộp lại khi xong |
| HI-72 | So số thực đúng ngay ngưỡng: đúng với số nhập tay, sai với `float32` hoặc số đọc từ file nén | Phần lớn số thập phân, như 0,1, không lưu được chính xác; mỗi kiểu số làm tròn một khác | Ghi sai số cho phép vào brief; test một giá trị nằm đúng ngưỡng ở cả `float32` và `float64` |
| HI-73 | Refactor làm đổi kết quả mà test vẫn đạt | Test chỉ xem vài giá trị, không xem thuộc tính và kiểu dữ liệu | Xuất mọi kết quả trước và sau, so từng file cả giá trị lẫn thuộc tính |
| HI-74 | Không biết bộ test có bắt được lỗi không | Test đạt không cho biết nó kiểm được gì | Cố ý làm hỏng mã từng chỗ một (dự án thứ hai: hơn 200 lần). Chỗ nào hỏng mà test không đỏ là chỗ thiếu test |
| HI-75 | Script tạo báo cáo hỏng sau khi đổi API | Bộ test không chạy các script đó | Chạy lại chúng sau mỗi đợt đổi API |
| HI-76 | Chạy tốt với thư viện mới, hỏng ở bản thấp nhất đã khai báo | Môi trường phát triển luôn cài bản mới nhất | Cài đúng bản thấp nhất trong một môi trường riêng rồi chạy test |
| HI-77 | Đổi công thức, kết quả cũ vẫn được dùng lại | File lưu sẵn chỉ được nhận ra theo tên | Đưa phiên bản công thức và đầu vào vào khóa của file lưu sẵn; test đổi công thức thì phải tính lại |

## 6. Đã kiểm thế nào

Mọi việc dưới đây làm trong ngày 2026-12-26.

- **Từng mục:** viết test trước, xem nó trượt đúng lý do, rồi mới sửa. Test chạy script như một chương trình riêng, trong kho git tạm.
- **Test có bắt được lỗi không (HI-74):** cố ý làm hỏng các script ở hơn 250 chỗ, mỗi lần một chỗ. Lượt đầu có 17 chỗ hỏng mà test vẫn đạt; đã bổ sung test cho tới khi chỗ nào hỏng cũng có test đỏ.
- **Làm theo hướng dẫn:** đi đúng từng bước của README trong kho tạm cho cả bốn cách làm việc: mỗi việc một nhánh hoặc người dùng tự commit, với một kho hoặc hai kho. Lần nào cũng có một vòng duyệt không đạt hoặc một từ riêng tư, để xem cái phải đỏ có đỏ không.
- **Cổng cũ và cổng mới:** chạy cổng của `ef1f60c` và cổng mới trên 300 commit thật của năm dự án, chỉ đọc. Cổng mới chậm hơn khoảng 0,1 giây mỗi lần, 14 commit cho kết quả khác, và từng chỗ khác được mở ra xem:
  - bớt: 43 lần báo nhầm `try` chỉ có `finally` trong test (HI-16);
  - thêm: `suppress` không có thẻ (HI-03) và script kiểm tra bị sửa mà không ai duyệt (HI-85);
  - thêm một lần chặn nhầm do chính bản sửa HI-51: `[tool.vercel]` là cấu hình triển khai. Nay được miễn.
- **Duyệt chéo:** ba vòng bằng model của nhà cung cấp khác, vòng nào cũng `CHƯA ĐẠT`. Phát hiện nào cũng được chạy lại trước khi sửa ([mục 2.7](#27-tìm-thêm-khi-một-model-khác-duyệt)).
- **Bản duyệt thật, chỉ đọc:** so bộ đọc cũ và mới trên 337 bản duyệt của năm dự án. Không bản đạt nào bị từ chối vì một Blocker không có thật. Dữ liệu riêng tư (HI-08) có trong bản duyệt của hai dự án.
- **`git push`:** test đẩy thật vào một kho giả trong thư mục tạm, không bao giờ tới GitHub.
- **Hồ sơ Codex:** cài thật trong WSL rồi chạy `check` với `codex-cli` 0.180.0: ghi được nhật ký, không sửa được brief, không đọc được khóa.

## 7. Cách cập nhật harness từ sổ này

1. Xem có phiên nào khác đang sửa kho này không (HI-63). Mỗi chủ đề một nhánh `harness/<chủ-đề>`; sửa script trước, tài liệu sau.
2. Viết test cho ca lỗi **và** ca sạch gần giống, xem ca lỗi trượt đúng lý do, rồi mới sửa. Đây là luật "paired rejection tests" trong [VERIFICATION-LAYERS.md](VERIFICATION-LAYERS.md). Đừng để test đặt sẵn những biến môi trường làm script chạy dễ hơn thực tế (HI-88).
3. Sửa script bảo vệ thì cổng báo `GUARD002`. Người dùng đồng ý rồi mới thêm `--allow-config-change <file>`, mỗi file một cờ.
4. Chạy lint và toàn bộ test theo [HARNESS-LINT.md](HARNESS-LINT.md). Máy bận thì chia theo file test và chạy ít tiến trình hơn (HI-79).
5. Dựng thư mục duyệt bằng `build_review.py`, rồi nhờ một model của nhà cung cấp khác duyệt đúng commit đó. Chạy lại từng phát hiện trước khi sửa (HI-21).
6. Gộp xong thì chép sang từng dự án theo [README, bước 3](../README.md#3-attach-the-harness-to-a-repository) và chạy cổng ở đó. File chép không được có lỗi nào (HI-11).
7. `agm` có bản riêng của nhiều quy tắc. Đổi tên lỗi, cách đọc bản duyệt hay cách đọc brief thì sửa cả kho `agm`, hoặc ghi vào [mục 1.2](#12-còn-mở).
8. Ghi "Đã sửa" vào mục đó, và xóa phần văn bản mà script đã thay thế.

**Thêm mục mới:** đặt vào đúng nhóm, dùng số tiếp theo (từ HI-124); ghi đủ hiện tượng, vì sao, cách sửa, test. Không ghi tên dự án, dữ liệu hay đường dẫn máy. Lỗi chưa tái hiện được thì ghi rõ là nghi ngờ.
