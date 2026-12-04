BỘ DỊCH TIẾNG ANH - 白と黒のアリス (Switch, Eden)
MG = script_1 (bản chính), raw = script (cùng game, bản cũ hơn), FD = script_70cdfe (Twilight line)
Cảnh thử nghiệm (ev16xx, evtest) bị bỏ qua: không dịch, copy nguyên khi build (config skip_files).

CÀI ĐẶT (một lần)
  1. Python 3.10+ (tick "Add python.exe to PATH"), rồi:  pip install openpyxl
  2. Đặt 3 thư mục script vào source\: script1 (MG), script (raw), script2 (FD)
  3. Đổi .env.example thành .env, điền GEMINI_API_KEY và/hoặc GROQ_API_KEY

QUY TRÌNH
  1. MAKE_WORKBOOK.bat      tạo Alice_EN.xlsx: TOC, Xung_ho, Huong_dan, sheet alice 1 (bản MG + raw), alice 2 (bản FD).
                            Muốn chia nhỏ: đặt rows_per_sheet = 2000 trong config.json (sẽ thành alice 1 01, alice 1 02...).
                            Nếu đã có Alice_EN.xlsx: tự sao lưu thành Alice_EN_backup.xlsx và giữ bản dịch cũ.
  2. TRANSLATE_SHEET1.bat   dịch sheet alice 1 (đóng Excel trước). Chạy lại để dịch tiếp.
  3. TRANSLATE_SHEET2.bat   dịch sheet alice 2. Dòng trùng với alice 1 được dùng lại, không gọi API.
  4. FIX_TAGS.bat / FIX_NAMES.bat / FIX_XUNGHO.bat  sửa thẻ, tên, đại từ (ô tô đỏ = kiểm tra tay)
  5. RULE.bat               xem trước rồi áp luật dấu câu (CHECK_RULE.bat chỉ xem)
  6. BUILD.bat              tạo dist\MG, dist\raw, dist\FD (đã thay tên người nói bằng names.csv, xem mục dưới).
                            Chép thư mục script cần dùng vào mod trong Eden (romfs\script).
  7. FONT.bat               vá khoảng cách chữ + tên mặc định nữ chính, tạo dist\FONT (xem mục KHOẢNG CÁCH CHỮ).

SHEET Xung_ho (bảng tên đầy đủ - sửa ở đây là đổi trong toàn bộ bản dịch)
  Cột A tên JP | B tên EN chuẩn | C Male/Female | D cách viết sai thường gặp, cách nhau bằng ;
  FIX_NAMES: nếu câu JP có tên X thì mọi cách viết sai của X trong cột D được sửa thành tên chuẩn ở mọi dòng.
  Thêm nhân vật mới: thêm dòng vào sheet này, rồi chạy FIX_NAMES / FIX_XUNGHO.

KHOẢNG CÁCH CHỮ (FONT.bat) - cách căn chữ giống mod CollarxMalice
  Game vẽ mọi chữ Latin bằng ô 36 px nhưng bước đi cố định 18 px, nên chữ rộng (W, m) dính nhau còn chữ hẹp (i, l) cách xa.
  fontfix.py làm hai việc, không cần sửa văn bản:
    - ghi bảng độ rộng từng ký tự (bước = mép phải nét chữ + 1 điểm, dấu cách 11) vào ô trống của font.fnt / font_b.fnt;
    - vá 1 hàm trong exefs\main (0x51d6c) để đọc bảng đó thay cho "18 nếu là ASCII, 32 nếu không". Ký tự Nhật vẫn 32.
  Làm một lần (hoặc khi đổi --track / --space):
    1. Lấy từ NSP gốc vào source\game\: romfs\font.fnt, romfs\font_b.fnt, exefs\main (bản JP 1.0.0, chưa vá).
       Cách 1: trong Eden bấm phải vào game > Dump ExeFS (lấy main) và Dump RomFS (lấy hai file font).
       Cách 2: engines\rrlib\tools\nsp.py của Otome Translator:
         python nsp.py romfs <file.nsp> source\game font.fnt font_b.fnt   (rồi đổi tên thư mục cho đúng romfs\...)
         python nsp.py exefs <file.nsp> source\game\exefs
    2. FONT.bat -> sinh dist\FONT\romfs\font.fnt, font_b.fnt và dist\FONT\exefs\main; logs\font_preview.png so chữ gốc (trên) với chữ đã vá (dưới).
    3. Chép dist\FONT\romfs\* vào romfs\ của mod và dist\FONT\exefs\main vào exefs\ của mod (Eden: Mods > Open Mod Data Location).
  Chỉnh: python fontfix.py --track 2 (hở nhiều hơn), --space 12 (dấu cách rộng hơn). python fontfix.py --check đọc lại dist\FONT.
  Font game không có vài ký tự: build.py tự đổi — thành ― (U+2015), é è à ï thành e e a i, U+2011 thành -, U+3000 thành dấu cách, ﹗ thành !
  (xem logs\char_report.txt). Ký tự nào chưa có cách thay sẽ được báo "CẢNH BÁO" khi build; thêm cách thay vào "char_map" trong config.json.

TÊN NGƯỜI NÓI (names.csv)
  Tên trên khung tên là chuỗi trong script ('スノウ ...), không nằm trong sheet. BUILD.bat đổi mỗi 'ký-hiệu ở tham số đầu của
  message / message-kw / message-nw thành "English" theo names.csv (cột jp, en, note). Thêm hoặc sửa tên ở file này rồi BUILD lại.
  - Tên đã chốt (sheet Xung_ho) để note trống; tên tôi tự đề xuất ghi "đề xuất" - cần đội dịch duyệt (Kalmia, Rui, Joker, Stella, Akiko,
    Tsuzuri, Heiya và các chức danh như Citizen A, Card Soldier A, ...). Tên ghép dùng ・ hoặc ＆ thành " & ".
  - en phải dưới 32 byte (bộ đệm tên của game) và chỉ dùng chữ font game có; ghi nhớ ngắn: khung tên rộng khoảng 11 chữ Nhật (~350 px).
  - 愛日梨 và ルナ (tên mặc định nữ chính / nữ phụ) không chỉ đổi trên khung tên: FONT.bat cũng ghi Airi / Luna đè lên chuỗi tên
    mặc định trong exefs\main. Game so tên người chơi với chuỗi này để chọn lời thoại "tên mặc định" (愛日梨) hay (name-w),
    nên phải bắt đầu game mới hoặc nhập lại tên, save cũ vẫn giữ tên mặc định cũ.
  - Chuỗi thử của nhà làm game (abc, ID02, Tester, かきくけこ...) để nguyên. logs\untranslated_speakers_*.txt liệt kê tên còn thiếu.

LƯU Ý
  - Ngắt dòng tự động: khi BUILD, thoại được ngắt theo từ, tối đa wrap_width (42) ký tự mỗi dòng (config.json).
    Câu quá max_lines (3) dòng được ghi vào logs\build_report.txt (dòng QUÁ 3 DÒNG) để rút gọn.
  - Khoảng cách chữ Latin: sửa bằng FONT.bat (mục KHOẢNG CÁCH CHỮ), không sửa được bằng văn bản.
  - Dòng speaker (chèn trước mỗi dòng thoại) chỉ để xem người nói, không được dịch, không chèn vào game.
  - Dòng "Gỡ lỗi" (message-kw, mes) không dịch tự động (debug_skip).
  - Dấu " bên trong câu tiếng Anh được đổi thành “ ” khi build để tránh hỏng file.
  - Lời thoại JP bắt đầu bằng 「 và kết thúc bằng 」 được bọc "…" trong bản dịch (engine vẽ thành “ ”), kể cả lời nữ chính viết bằng
    (name-w)/(name-b). Dấu " bên trong câu (thuật ngữ như "Alice") thành ‘Alice’ cho khỏi lồng “ “ ” ”; đặt "nested_quotes": "straight"
    trong config.json nếu muốn dấu ' thẳng. Suy nghĩ （ ） và dẫn truyện giữ nguyên. Tắt hết: "quote_speech": false.
    Câu có nhiều đoạn thoại ("A," he said. "B.") được giữ nguyên.
  - Chưa làm: thu nhỏ chữ khi tràn khung (chưa biết khung thoại của engine), chữ ghép bằng str-append, màn hình nhập tên.
    Chữ đã chạy theo bước chữ mới nên dòng ngắn hơn trước; wrap_width 42 chưa chỉnh lại theo độ rộng mới (chưa đo trong game).
  - Khoá API không được dán vào chat hay gửi cho ai.
