# Dating agent

Trợ lý hẹn hò chạy trên máy bạn: soạn tin nhắn bằng giọng văn của bạn, **bạn duyệt rồi mới gửi**,
và tóm tắt, chấm điểm mức độ tương hợp với từng người bạn đang nói chuyện.

## Agent làm được gì (giai đoạn 1)

| Yêu cầu | Cách làm |
|---|---|
| Nguồn tri thức là giọng văn và hiểu biết về bạn | `data/profile.yaml`: thông tin bản thân, tin nhắn mẫu, ghi chú phong cách. Mỗi lần bạn **sửa** một bản nháp, cặp (nháp, bản sửa) được lưu lại và đưa vào prompt lần sau, nên agent dần viết giống bạn hơn. |
| Có giới hạn | Hai lớp. (1) Prompt: không bịa thông tin ngoài hồ sơ, không tiết lộ thông tin riêng tư, không cam kết thay bạn, không phủ nhận nếu bị hỏi có phải AI. (2) Code kiểm tra lại mọi bản nháp (`guardrails.py`): số điện thoại, email, link, số tài khoản, hẹn gặp, tiền bạc, chuyển sang Zalo/Telegram, nội dung nhạy cảm, độ dài. Tin nhắn đến cũng được soát dấu hiệu lừa đảo. |
| Cư xử theo mức quan hệ | `relationship_levels` trong hồ sơ: mỗi mức (người lạ, đang tìm hiểu, ...) có mục tiêu, hành vi, chủ đề được và không được nói, cách né khi bị hỏi sâu, ví dụ. Mỗi người được gán một mức (mặc định mức đầu tiên); phần đánh giá gợi ý khi nào nên chuyển mức, bạn tự quyết. Mức có `requires_owner_confirmation: true` (vd người đặc biệt) agent không bao giờ gợi ý, chỉ bạn gán. Mỗi người có thêm ghi chú bạn xác nhận (ký ức chung, inside joke, điều được phép chia sẻ). |
| Quy tắc bảo mật và quyền dùng thông tin | `privacy`: quy tắc đặt đầu prompt, ưu tiên cao hơn mọi phần khác. `info_permissions`: bảng từng loại thông tin x mức quan hệ (Có / Hạn chế / Chọn lọc / Duyệt / Không). Mô hình phải khai báo loại thông tin đã dùng; code đối chiếu với bảng: "Duyệt" thì bắt bạn tự quyết, "Không" thì báo vi phạm. |
| Tinh tế, không máy móc | `warmth`: lớp EQ đặt lên giọng gốc (nên làm / tránh), không được phá quy tắc bảo mật hay giới hạn mức quan hệ. |
| Giả lập chat | Bạn đóng vai người kia, agent trả lời như bạn hoặc tự mở lời. Mỗi lượt hiện phương án khác, cảnh báo và chỗ ngoài đời agent sẽ dừng lại. Sửa câu trả lời thì agent học từ bản sửa. Cuộc giả lập không lẫn vào danh sách thật. |
| Draft và bạn approve | Mỗi lần soạn cho 2-3 phương án kèm lý do và cảnh báo. Bạn duyệt, sửa hoặc bỏ. Agent **không tự gửi** gì cả. |
| Tóm tắt, tiến độ, đánh giá tương hợp | `assess`: tóm tắt, những điều đã biết, giai đoạn (mở đầu / tìm hiểu / thân hơn / có thể gặp / chững lại), điểm từng tiêu chí có dẫn chứng, điểm cộng, điểm đáng lo, dealbreaker, câu hỏi nên tìm hiểu tiếp, gợi ý bước tiếp theo. `report`: bảng xếp hạng tất cả đối tượng. |

Điểm tổng (0-100) được tính bằng code từ điểm từng tiêu chí và trọng số bạn đặt, không để mô hình
tự cho điểm tổng. Tiêu chí chưa đủ thông tin chỉ tính nửa trọng số, chạm dealbreaker thì tối đa 20.

## Vì sao chưa tự động gửi tin trên Tinder / Facebook

Tinder và Facebook không có API công khai để đọc và gửi tin nhắn cá nhân. Tự động hoá bằng cách giả lập
trình duyệt hay dùng API không chính thức vi phạm điều khoản của họ và dễ bị khoá tài khoản. Vì vậy
giai đoạn 1 dùng quy trình **copy - dán**: bạn dán tin nhắn của đối phương vào agent, duyệt bản nháp,
agent tự copy bản đã duyệt vào clipboard để bạn dán sang app.

## Cài đặt

```bash
pip install -e .
dating-agent init            # tạo data/profile.yaml từ file mẫu
# sửa data/profile.yaml: thông tin, tin nhắn mẫu thật của bạn, tiêu chí, giới hạn
ant auth login               # hoặc: export ANTHROPIC_API_KEY=...
```

Mô hình mặc định là `claude-opus-5-5`, đổi bằng biến môi trường `DATING_AGENT_MODEL`. Dữ liệu (hồ sơ,
hội thoại) nằm trong thư mục `data/` trên máy bạn, đã được loại khỏi git.

## Dùng giao diện web

```bash
dating-agent serve           # mở http://127.0.0.1:8000
```

Muốn thử trước: ở mục **Giả lập chat**, nhập tên nhân vật, chọn mức quan hệ, rồi nhắn như người đó
hoặc bấm **Để agent tự nhắn tiếp**. Trên dòng lệnh: `dating-agent simulate "Bạn thân" --level friends`.

Thêm đối tượng, dán tin nhắn, bấm **Soạn nháp**, chọn **Duyệt** hoặc **Sửa**, rồi bấm **Đánh giá**
khi đã nói chuyện được một lúc.

## Dùng dòng lệnh

```bash
dating-agent add Linh --app tinder --bio "28t, thích leo núi"
dating-agent msg Linh "Chào bạn, cuối tuần bạn hay làm gì?"
dating-agent paste Linh < hoithoai.txt     # nhiều dòng 'Tên: nội dung', dòng 'Me:' là của bạn
dating-agent draft Linh --hint "hỏi về công việc"
dating-agent approve 1 --variant 2          # hoặc --edit "nội dung bạn sửa"
dating-agent levels                          # xem các mức quan hệ
dating-agent level Linh getting_to_know      # chuyển mức cho Linh
dating-agent note Linh "Inside joke: ..."    # ghi chú bạn xác nhận cho Linh
dating-agent assess Linh
dating-agent report
```

## Cấu trúc

```
config/profile.example.yaml   hồ sơ mẫu
dating_agent/profile.py        đọc hồ sơ
dating_agent/guardrails.py     lớp giới hạn bằng code
dating_agent/drafter.py        soạn nháp, duyệt, học từ bản sửa
dating_agent/assessor.py       tóm tắt, chấm điểm, báo cáo tổng
dating_agent/llm.py            gọi Claude (structured output)
dating_agent/store.py          SQLite
dating_agent/cli.py, web.py    giao diện
tests/                         test chạy không cần API key
```

## Hướng phát triển

- Nhập hội thoại từ file tải dữ liệu của Facebook / Tinder (Download your information).
- Tự gửi những tin "an toàn" (không có cảnh báo nào) sau khi bạn đã duyệt đủ nhiều bản nháp.
- Nhắc việc: ai đang chờ bạn trả lời quá lâu, ai đã chững lại.
- Bộ test đánh giá chất lượng giọng văn từ các lần bạn sửa nháp.
