BỘ DỊCH TIẾNG ANH - 白と黒のアリス (Switch, Eden)
MG = script_1 (bản chính), raw = script (cùng game, bản cũ hơn), FD = script_70cdfe (Twilight line)
Cảnh thử nghiệm (ev16xx, evtest) bị bỏ qua: không dịch, copy nguyên khi build (config skip_files).

NSP CÓ BA CHƯƠNG TRÌNH - mod phải đặt đúng thư mục của chương trình (rất dễ nhầm, sai là màn hình đen, log không báo lỗi)
  0100a460141b8000  AliceMPA   trình chọn game (hai ô: 白と黒のアリス / Twilight line). Không vá exe; romfs chỉ có ảnh Caution (UI.bat).
  0100a460141b8001  AliceNX    白と黒のアリス gốc. Script y hệt source\script1 (MG)  -> sheet "alice 1", dist\MG
  0100a460141b8002  AliceFDNX  Twilight line. Script y hệt source\script2 (FD)      -> sheet "alice 2", dist\FD
  Mod Ryujinx/Astris: <sdcard>\atmosphere\contents\0100a460141b8001\{exefs\main, romfs\font.fnt, font_b.fnt, romfs\script\*.qui,
  romfs\menu|sys|manual (ảnh UI)}; màn chọn game: contents\0100a460141b8000\romfs\menu\caution.bntx.gz
  (ví dụ ~/Documents/Ryujinx/sdcard/atmosphere/contents/...). Vào game bằng ô bên trái ở màn hình chọn.
  Mỗi chương trình có exefs\main riêng (hàm bước chữ nằm ở địa chỉ khác nhau): không dùng exe của chương trình này cho chương trình kia.
  nsp.py romfs/exefs (engines\rrlib\tools) mặc định lấy chương trình LỚN NHẤT = Twilight line (...8002), không phải game gốc.

CÀI ĐẶT (một lần)
  1. Python 3.10+ (tick "Add python.exe to PATH"), rồi:  pip install openpyxl pillow numpy   (pillow, numpy cho UI.bat)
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
  8. UI.bat                 giao diện tiếng Anh: ảnh nút/nhãn + chuỗi trong exe, tạo dist\UI (xem mục GIAO DIỆN). Chạy SAU FONT.bat.

SHEET Xung_ho (bảng tên đầy đủ - sửa ở đây là đổi trong toàn bộ bản dịch)
  Cột A tên JP | B tên EN chuẩn | C Male/Female | D cách viết sai thường gặp, cách nhau bằng ;
  FIX_NAMES: nếu câu JP có tên X thì mọi cách viết sai của X trong cột D được sửa thành tên chuẩn ở mọi dòng.
  Thêm nhân vật mới: thêm dòng vào sheet này, rồi chạy FIX_NAMES / FIX_XUNGHO.

KHOẢNG CÁCH CHỮ (FONT.bat) - cách căn chữ giống mod CollarxMalice
  Game vẽ mọi chữ Latin bằng ô 36 px nhưng bước đi cố định 18 px, nên chữ rộng (W, m) dính nhau còn chữ hẹp (i, l) cách xa.
  fontfix.py làm hai việc, không cần sửa văn bản:
    - ghi bảng độ rộng từng ký tự (bước = mép phải nét chữ - 1 điểm, dấu cách 10) vào ô trống của font.fnt / font_b.fnt;
    - vá 1 hàm trong exefs\main (MG: 0x5108c, FD: 0x51d6c, tự tìm bằng 10 lệnh gốc) để đọc bảng đó thay cho "18 nếu là ASCII, 32 nếu không". Ký tự Nhật vẫn 32.
  Làm một lần (hoặc khi đổi --track / --space):
    1. Lấy từ NSP gốc vào source\game\ (bản JP 1.0.0, chưa vá):
         romfs\font.fnt, romfs\font_b.fnt   (hai chương trình dùng chung, giống hệt nhau)
         exefs\MG\main                      (chương trình ...8001, AliceNX)
         exefs\FD\main                      (chương trình ...8002, AliceFDNX; không bắt buộc)
       Cách 1: trong Eden bấm phải vào game > Dump ExeFS / Dump RomFS, chọn đúng chương trình.
       Cách 2: engines\rrlib\tools\nsp.py của Otome Translator chỉ lấy được ...8002; muốn ...8001 phải chọn NCA program có
               titleid ...8001 (xem program_nca trong nsp.py: nó chọn NCA lớn nhất).
    2. FONT.bat -> sinh dist\FONT\romfs\font.fnt, font_b.fnt và dist\FONT\exefs\MG\main (+ FD\main); logs\font_preview.png so chữ gốc (trên) với chữ đã vá (dưới).
    3. Chép dist\FONT\romfs\* và dist\MG (thành romfs\script) vào mod ...8001, dist\FONT\exefs\MG\main vào mod ...8001\exefs\main.
  Chỉnh: python fontfix.py --track 0 (hở nhiều hơn; mặc định -1), --space 12 (dấu cách rộng hơn; mặc định 10). python fontfix.py --check đọc lại dist\FONT.
  Thu hẹp chữ: --squeeze 0.85 co chữ cái 15% theo chiều ngang nhưng KHÔNG giúp dòng dài hơn (engine tự xuống dòng ở 50 cột, xem mục LƯU Ý),
    nên mặc định là --squeeze 1 (chữ rộng như gốc, giống bản chưa thu hẹp). Đổi --squeeze không cần BUILD lại.
  Font game không có vài ký tự: build.py tự đổi — thành ― (U+2015), é è à ï thành e e a i, U+2011 thành -, U+3000 thành dấu cách, ﹗ thành !
  (xem logs\char_report.txt). Ký tự nào chưa có cách thay sẽ được báo "CẢNH BÁO" khi build; thêm cách thay vào "char_map" trong config.json.

GIAO DIỆN (UI.bat = ui_tex.py rồi exe_ui.py)
  Chữ giao diện không nằm trong script/sheet: một phần là ẢNH trong romfs, phần còn lại là chuỗi UTF-8 trong exefs\main.
  Làm cho cả MG (...8001) và Twilight line (FD, ...8002).
  - ui_tex.py + ui_text.csv: 31 ảnh MG + 32 ảnh FD. Nút Ⓐ決定/Ⓑ戻る... (chữ Anh đặt sát biểu tượng như bản Nhật), nhãn màn Option
    (−/+ ở hai đầu thanh trượt), dòng hướng dẫn Album, hồ sơ 6 nhân vật màn Status, màn Caution (game + màn chọn game), trang hướng
    dẫn phím (manual\001), dòng bản quyền. FD: 18 ảnh giống hệt MG (dùng lại cách làm của MG), thêm opt_label3/4/5 (Voice Volume,
    Kalmia/Stella/Rui/Others, phím tắt), hồ sơ Status mới. Dòng riêng của FD trong ui_text.csv ghi file là FD:tên_file.
    Xoá chữ Nhật bằng nội suy nền rồi vẽ Times New Roman Bold; xem trước (trên gốc, dưới mới) ở logs\ui_preview.
    Ảnh gốc: source\ui\MG\romfs\..., source\ui\FD\romfs\..., source\ui\LAUNCHER\romfs\menu\caution.bntx.gz - lấy đúng chương trình.
  - exe_ui.py + exe_ui.csv (MG, 227 chuỗi) / exe_ui_fd.csv (FD, 148 chuỗi): hộp thoại hỏi/báo, tên chương, kết thúc, tên cảnh/nhạc,
    48 tóm tắt chương, nút màn nhập tên Back/Reset/Delete/OK. Ghi đè tại chỗ, chữ Anh không được dài hơn số byte chữ Nhật; độ rộng đo
    bằng bảng bước chữ của FONT.bat (giới hạn theo nhóm, tính chung chữ Nhật của MG và FD; xem dòng đầu logs\exe_ui_<MG|FD>_report.txt).
    Tóm tắt chương viết liền một đoạn trong ô en, tool tự ngắt (mỗi dòng <= 560 px / 36 ký tự, <= 6 dòng).
    Không dịch: アリス, 女王 (game so sánh chuỗi).
    python exe_ui.py --prog FD chỉ dựng một chương trình; python exe_ui.py --check kiểm tra lại dist\UI\*\exefs\main.
  - namekbd.py (exe_ui.py tự gọi): màn nhập tên thành bàn phím gõ thẳng như Code:Realize: 4 hàng A–M / N–Z / a–m / n–z
    (13 phím mỗi hàng, cột cách 48 px trải đúng bề rộng lưới kana cũ). Bấm A là chữ vào tên ngay (không còn ô ứng viên),
    B xoá chữ cuối, đủ 5 ký tự (giới hạn của game) thì con trỏ tự sang OK. Ba lệnh code sửa (tìm bằng chuỗi lệnh gốc, MG
    và FD cùng dạng): dựng lưới bỏ cột >= 13 thay cho cột 5/11, x ô = cột*48 + 90 thay cho cột*36 + 90, bấm phím nhảy
    thẳng vào đoạn chọn ứng viên số 0. Ô tên có 5 gạch cách 32 px: 5 lệnh vẽ ô tên đi qua một đoạn code mới ở cuối .text
    đổi chữ ASCII thành chữ toàn khổ (Ｌｕｎａ, cùng nét, canh giữa ô 32) chỉ lúc vẽ, nên mỗi chữ nằm đúng trên gạch của nó;
    tên lưu trong game vẫn là ASCII. Chuỗi chữ ghi vào vùng các chuỗi ứng viên kana cũ (chỉ bảng phím trỏ tới), sửa
    addend RELA của bảng. Ba nút: Delete nằm giữa Reset và OK (khoảng cách hai bên bằng nhau), ô vàng khi chọn nới
    theo chữ (lệnh mov w8,#72 của từng nút).
  exe_ui.py đọc dist\FONT\exefs\<MG|FD>\main nên dist\UI\<MG|FD>\exefs\main ĐÃ GỒM bản vá khoảng cách chữ: dùng file này thay cho exe của FONT.
  Cài: dist\UI\MG\romfs\* -> contents\0100a460141b8001\romfs\ ; dist\UI\MG\exefs\main -> contents\0100a460141b8001\exefs\main ;
       dist\UI\FD\romfs\* -> contents\0100a460141b8002\romfs\ ; dist\UI\FD\exefs\main -> contents\0100a460141b8002\exefs\main
       (FD cũng cần dist\FONT\romfs\font.fnt, font_b.fnt trong contents\0100a460141b8002\romfs\ - exe đọc bảng bước chữ trong đó) ;
       dist\UI\LAUNCHER\romfs\* -> contents\0100a460141b8000\romfs\ (chỉ romfs, không chép exe vào 8000).
  Chưa làm: chữ trên logo/ảnh tiêu đề.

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
  - Engine tự xuống dòng khi một dòng quá 50 CỘT (chữ ASCII 1 cột, ký tự khác 2 cột, đo bằng quy tắc gốc 18/32 px, KHÔNG theo bảng bước chữ
    của FONT.bat) - đo từ thử trong game: dòng 50 chữ vẫn vừa, ký tự thứ 51 (dấu cách) bị đẩy xuống dòng sau. Vì vậy config "wrap_cols": 50
    (ưu tiên hơn wrap_px): BUILD ngắt theo cột, dấu \" tính 2 cột (thành “ ”), [name-w]/[name-b] 6 cột. Backlog không bị giới hạn này.
  - Ngắt dòng tự động: khi BUILD, thoại được ngắt theo từ, tối đa wrap_px (768) pixel mỗi dòng, đo bằng bước chữ trong
    dist\FONT\romfs\font.fnt (nên chạy FONT.bat trước BUILD). 768 px = 24 chữ Nhật; dòng Nhật dài nhất trong game là 800 px.
    Chưa có dist\FONT thì ngắt theo wrap_width (42) ký tự. [name-w]/[name-b] tính như 6 chữ.
    Engine treo (không bấm tiếp được) khi MỘT message quá 3 dòng, nên câu quá max_lines (3) dòng được TÁCH thành nhiều message liên tiếp
    ("split_pages": true trong config.json): ngắt giữa hai câu nếu được, không thì giữa hai dòng; trang đầu giữ voice, trang sau voice nil,
    người nói giữ nguyên. Cha là if/else thì bọc (begin ...). Mỗi lần tách ghi một dòng TÁCH n TRANG vào logs\build_report.txt;
    QUÁ 3 DÒNG chỉ còn khi tắt split_pages hoặc không tách được.
  - Khoảng cách chữ Latin: sửa bằng FONT.bat (mục KHOẢNG CÁCH CHỮ), không sửa được bằng văn bản.
  - Dòng speaker (chèn trước mỗi dòng thoại) chỉ để xem người nói, không được dịch, không chèn vào game.
  - Dòng "Gỡ lỗi" (message-kw, mes) không dịch tự động (debug_skip).
  - Dấu " bên trong câu tiếng Anh được đổi thành “ ” khi build để tránh hỏng file.
  - Lời thoại JP 「…」: mặc định KHÔNG bọc " ngoài ("quote_speech": false trong config.json), build còn gỡ dấu " bao ngoài / dấu lẻ ở đầu
    cuối câu. Thuật ngữ trong câu ("Alice") giữ “Alice” kiểu kép. Bật "quote_speech": true thì lời thoại được bọc “ ” và thuật ngữ bên
    trong thành ‘Alice’ cho khỏi lồng. Suy nghĩ （ ） và dẫn truyện giữ nguyên.
    Câu có nhiều đoạn thoại ("A," he said. "B.") được giữ nguyên.
  - Dòng game ghép bằng (str-append "chữ" (name-w) "chữ") (như （私の名前は、Luna） ở ev0101) giờ được trích như dòng thoại có thẻ
    [name-w]/[name-b]. Hai dòng của ev0101 đã được thêm vào sheet alice 1 01 (ID ...029a/029b). extra_translations.csv
    (kind,speaker,jp,en,note) dùng cho dòng nào chưa có trong sheet; ô trong sheet được ưu tiên. str-append có thành phần khác (số, biến) vẫn chưa hỗ trợ.
  - Chưa làm: thu nhỏ chữ khi tràn khung (chưa biết khung thoại của engine). Màn nhập tên: xem namekbd.py ở mục GIAO DIỆN.
    wrap_px 768 suy ra từ độ rộng các dòng Nhật trong script (khung chắc chắn chứa được), chưa đo bề rộng khung thật trong game.
  - Khoá API không được dán vào chat hay gửi cho ai.
