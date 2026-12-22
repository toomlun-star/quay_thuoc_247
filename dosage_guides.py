"""Vietnamese leaflet-based default dosage/usage guide inference for ThơmCare products."""

from __future__ import annotations

import re
import unicodedata


def _norm(text: str) -> str:
    s = unicodedata.normalize("NFKC", str(text or "")).lower().strip()
    s = re.sub(r"\s+", " ", s)
    return s


def _has_any(haystack: str, keywords: tuple[str, ...]) -> bool:
    return any(kw in haystack for kw in keywords)


def infer_dosage_guide(
    name: str,
    category: str = "",
    product_type: str = "otc",
    unit: str = "",
) -> str:
    """Return a concise, leaflet-grounded Vietnamese usage/dosage guide for a product."""
    n = _norm(name)
    cat = _norm(category)
    u = _norm(unit)
    pt = _norm(product_type)

    # 1. Medical supplies & non-drug devices (check specific supplies early)
    if cat == "vật tư y tế" or pt == "supply":
        if _has_any(n, ("giảm sẹo", "gel bôi", "kem ", "trị sẹo")):
            return "Làm sạch vùng da, thoa lớp mỏng 2-3 lần/ngày"
        if _has_any(n, ("miếng dán hạ sốt", "hạ sốt")):
            return "Bóc màng bảo vệ, dán lên trán/vùng da sạch (thay sau 8-10 giờ)"
        if _has_any(n, ("salonsip", "salonpas", "cao dán", "miếng dán")):
            return "Dán ngoài da vùng đau nhức 1-2 lần/ngày (tránh vết thương hở)"
        if _has_any(n, ("sterimar", "nebial", "xịt mũi", "nước muối", "rửa mũi")):
            return "Xịt/rửa mỗi bên mũi 1-2 nhát x 2-4 lần/ngày để vệ sinh, thông mũi"
        if _has_any(n, ("bơm tiêm", "bơm tiểu đường", "kim tiêm", "kim lấy")):
            return "Dùng 1 lần vô khuẩn theo đúng quy trình y tế, bỏ vào hộp rác sắc nhọn"
        if _has_any(n, ("que thử", "test ", "thai")):
            return "Lấy mẫu theo hướng dẫn trên bao bì, đọc kết quả đúng thời gian quy định"
        if _has_any(n, ("urgo", "băng cá nhân", "gạc", "băng keo", "băng cuộn")):
            return "Sát khuẩn sạch vết thương rồi dán/băng; thay mới hằng ngày hoặc khi ướt"
        if _has_any(n, ("băng cố định", "đai", "nẹp", "băng thun")):
            return "Đeo/quấn cố định vừa khít vùng khớp, tránh quá chặt cản trở tuần hoàn"
        if _has_any(n, ("gel bôi trơn", "bao cao su", "bcs")):
            return "Dùng trực tiếp khi quan hệ theo hướng dẫn vệ sinh trên bao bì"
        if _has_any(n, ("nhiệt kế", "máy đo", "huyết áp")):
            return "Đo khi nghỉ ngơi yên tĩnh theo đúng hướng dẫn thiết bị"
        if _has_any(n, ("cồn", "oxy già", "povidon", "pvp", "sát khuẩn")):
            return "Thấm bông lau/rửa ngoài da vùng cần sát khuẩn 1-2 lần/ngày"
        return "Sử dụng trực tiếp theo đúng hướng dẫn và bảo quản ghi trên bao bì"

    # 2. Infusion / injection medicines (hospital/medical-staff administration)
    if _has_any(n, ("dịch truyền", "truyền ", "natriclorid 0.9% 250", "natri clorid 0,9% 100", "nacl kabi", "ringer", "glucose 5%")):
        return "Truyền tĩnh mạch chậm theo chỉ định và theo dõi trực tiếp của bác sĩ"
    if _has_any(n, ("ống tiêm", "tiêm ", "solu medrol", "depo medrol", "cerebrolysin")):
        return "Thuốc tiêm kê đơn: tiêm bắp/tĩnh mạch theo đúng y lệnh của bác sĩ"

    # 3. Fever / pain / cold-flu
    if _has_any(n, ("efferalgan", "paracetamol", "hapacol", "paralmax", "panadol", "falgankid", "phazandol", "phaanedol", "glotadol", "pacemin", "mexcold", "pabemin", "sara")):
        if _has_any(n, ("viên đặt", "đặt hậu môn")):
            return "Đặt hậu môn 1 viên/lần khi sốt >38,5°C, cách nhau 6 giờ nếu cần"
        if _has_any(n, ("80mg", "150mg", "160mg", "250mg", "siro", "60ml", "5ml", "falgankid", "sara", "pabemin")):
            return "Trẻ em uống 10-15 mg/kg/lần khi sốt >38,5°C, cách 4-6 giờ (tối đa 4 lần/ngày)"
        if _has_any(n, ("sủi", "viên sủi")):
            return "Pha tan 1 viên vào 150-200ml nước, uống cách 4-6 giờ khi sốt/đau (tối đa 4g/ngày)"
        return "Người lớn: uống 1 viên/lần khi đau/sốt, cách 4-6 giờ (tối đa 6-8 viên/ngày)"

    if _has_any(n, ("tiffy", "decolgen", "rhumenol", "ameflu", "coldacmin", "biviflu", "cảm cúm", "cảm xuyên hương", "atussin", "adkold", "vingen cảm")):
        if _has_any(n, ("siro", "30ml", "60ml")):
            return "Trẻ em: uống 5-10ml/lần; người lớn 10-15ml/lần x 3 lần/ngày sau ăn"
        return "Người lớn: uống 1 viên/lần x 2-3 lần/ngày sau ăn (tránh lái xe nếu buồn ngủ)"

    if _has_any(n, ("ibuprofen", "brufen", "mofen")):
        if _has_any(n, ("siro", "60ml", "ống", "20mg/ml")):
            return "Trẻ em uống 5-10 mg/kg/lần sau ăn khi sốt >38,5°C/đau, cách 6-8 giờ"
        return "Người lớn: uống 1 viên/lần x 2-3 lần/ngày ngay sau bữa ăn"

    if _has_any(n, ("aspirin",)):
        if _has_any(n, ("81", "100")):
            return "Uống 1 viên/lần/ngày sau ăn (theo chỉ định tim mạch của bác sĩ)"
        return "Uống 1 viên/lần ngay sau ăn khi đau/sốt, cách 4-6 giờ"

    # 4. Antibiotics
    if _has_any(n, ("augmentin", "curam", "auclatyl", "augbactam", "augxicine", "klamentin", "amoxicillin/clav")):
        if _has_any(n, ("1g", "1000", "875")):
            return "Người lớn: uống 1 viên/lần x 2 lần/ngày ngay đầu bữa ăn (theo đơn BS)"
        if _has_any(n, ("625", "500/125", "500mg/62,5", "500/62,5")):
            return "Người lớn: uống 1 viên/lần x 2-3 lần/ngày ngay trước ăn (theo đơn BS)"
        return "Pha uống chia 2-3 lần/ngày theo cân nặng ngay đầu bữa ăn (theo đơn BS)"

    if _has_any(n, ("amoxicillin", "ampicillin", "cephalexin")):
        return "Người lớn: uống 1 viên/lần x 3 lần/ngày (đủ 5-7 ngày theo đơn BS)"

    if _has_any(n, ("cefuroxim", "cefurovid", "zinnat", "cefpodoxim", "cefixim", "cefaclor", "cefdinir")):
        if _has_any(n, ("gói", "siro", "100mg/5ml", "50mg")):
            return "Pha uống chia 2 lần/ngày theo cân nặng và chỉ định của bác sĩ"
        return "Người lớn: uống 1 viên/lần x 2 lần/ngày sau ăn (theo đơn BS)"

    if _has_any(n, ("azithromycin", "azitro", "zithromax")):
        if _has_any(n, ("gói", "siro", "200mg/5ml")):
            return "Uống 1 lần/ngày theo cân nặng trong 3 ngày (theo đơn BS)"
        return "Người lớn: uống 1 viên/lần/ngày cách xa bữa ăn, dùng 3-5 ngày (theo đơn BS)"

    if _has_any(n, ("clarithromycin", "klacid", "clabact")):
        if "mr" in n:
            return "Uống 1 viên/lần/ngày trong bữa ăn, nuốt nguyên viên (theo đơn BS)"
        if _has_any(n, ("siro", "125mg/5ml")):
            return "Lắc đều, uống 7,5 mg/kg/lần x 2 lần/ngày theo cân nặng (theo đơn BS)"
        return "Người lớn: uống 1 viên/lần x 2 lần/ngày (theo đơn BS)"

    if _has_any(n, ("ciprofloxacin", "ciprom", "scanax", "levofloxacin", "moxifloxacin", "ofloxacin")):
        return "Người lớn: uống 1 viên/lần x 1-2 lần/ngày với nhiều nước (theo đơn BS)"

    if _has_any(n, ("metronidazol", "gerdogyl", "tinidazol")):
        return "Uống 1 viên/lần x 2-3 lần/ngày trong hoặc sau ăn (kiêng rượu bia, theo đơn BS)"

    if _has_any(n, ("tetracyclin", "doxycyclin", "minocyclin")):
        return "Uống 1 viên/lần x 2 lần/ngày với nhiều nước, giữ tư thế đứng sau uống (theo đơn BS)"

    if _has_any(n, ("trimeseptol", "biseptol", "cotrimoxazol")):
        return "Người lớn: uống 1-2 viên/lần x 2 lần/ngày sau ăn (theo đơn BS)"

    # 5. Antivirals
    if _has_any(n, ("acyclovir", "aciclovir", "agiclovir", "mediclovir", "acypes")):
        if _has_any(n, ("5g", "2g", "tube", "tuýp", "cream", "bôi")) or u == "tuýp":
            return "Bôi lớp mỏng lên vùng mụn nước 5 lần/ngày (cách 4 giờ) trong 5-10 ngày"
        if "800" in n:
            return "Zona/Thủy đậu người lớn: uống 1 viên/lần x 5 lần/ngày trong 7 ngày (theo đơn BS)"
        return "Uống 1 viên/lần x 3-5 lần/ngày theo chỉ định của bác sĩ"

    if _has_any(n, ("flustad", "tamiflu", "oseltamivir")):
        return "Người lớn: uống 1 viên/lần x 2 lần/ngày trong 5 ngày (theo đơn BS)"

    # 6. Antifungals
    if _has_any(n, ("diflucan", "fluconazol")):
        return "Uống 1 viên liều duy nhất (hoặc theo phác đồ chỉ định của bác sĩ)"
    if _has_any(n, ("sporal", "itraconazol")):
        return "Uống 1-2 viên/lần x 1-2 lần/ngày ngay sau bữa ăn no (theo đơn BS)"
    if _has_any(n, ("nyst", "nystatin")):
        return "Pha rơ miệng hoặc uống chia 2-3 lần/ngày sau ăn/bú"
    if _has_any(n, ("nizoral", "jasunny", "climpirox", "ciclo", "dầu gội")):
        return "Thoa lên tóc ướt, để 3-5 phút rồi xả sạch; gội 2 lần/tuần"
    if _has_any(n, ("terbiskin", "terbinafin", "ketoconazol", "cồn hắc lào", "asa")) or (cat == "kháng nấm" and _has_any(n, ("tube", "cream", "tuýp", "bôi", "lọ"))):
        return "Rửa sạch lau khô, bôi/chấm lớp mỏng vùng da tổn thương 1-2 lần/ngày"

    # 7. Gynecology / Vaginal suppositories & contraceptives
    if _has_any(n, ("canesten", "penotran", "polygynax", "tergynan", "vaginapoly", "vigirmazole", "valygyno", "avalo", "canday", "chimitol", "tekynan", "gynoflor", "novofemi", "vaginax", "viên đặt")):
        if _has_any(n, ("tube", "cream", "tuýp")):
            return "Rửa sạch lau khô, bôi lớp mỏng vùng tổn thương 2 lần/ngày"
        return "Đặt sâu vào âm đạo 1 viên mỗi tối trước khi đi ngủ (dùng đủ liệu trình)"

    if _has_any(n, ("postinor", "trifeme 72h", "khẩn cấp")):
        return "Uống 1 viên càng sớm càng tốt trong vòng 72 giờ sau khi quan hệ"
    if _has_any(n, ("marvelon", "mercilon", "regulon", "rigevidon", "diane 35", "drosperin", "yasmin", "newchoice", "cyclo progynova")):
        return "Uống 1 viên/ngày vào 1 giờ cố định theo thứ tự mũi tên trên vỉ"
    if _has_any(n, ("duphaston", "utrogestan", "cyclogest", "orgametril", "progynova", "valiera", "estraceptin", "methylergo")):
        return "Uống hoặc đặt theo đúng liều chỉ định sản phụ khoa của bác sĩ"
    if _has_any(n, ("gynofar", "ddvs", "dung dịch vệ sinh", "intimate")):
        return "Rửa nhẹ nhàng vùng kín ngoài da ngày 1-2 lần rồi tráng sạch bằng nước"

    # 8. Corticosteroids & Systemic anti-inflammatory
    if _has_any(n, ("medrol", "methylprednisolon", "prednisolon", "metasone", "mekocetin", "daleston")):
        if _has_any(n, ("daleston", "siro", "30ml", "75ml")):
            return "Uống chia 2-3 lần/ngày ngay sau ăn theo cân nặng và đơn bác sĩ"
        return "Uống 1 liều buổi sáng (hoặc chia liều) ngay sau ăn no theo đơn BS"

    # 9. Musculoskeletal / Pain / Enzymes / Oils
    if _has_any(n, ("alphachymotrypsin", "bromelain", "bropazym", "danzem", "serapid")):
        return "Uống hoặc ngậm dưới lưỡi 1-2 viên/lần x 2-3 lần/ngày (tăng hấp thu)"
    if _has_any(n, ("celecoxib", "meloxicam", "diclofenac", "piroxicam", "etoricoxib")):
        return "Uống 1 viên/lần x 1-2 lần/ngày ngay sau bữa ăn no (theo đơn BS)"
    if _has_any(n, ("forgout", "febuxostat", "allopurinol")):
        return "Uống 1 viên/lần/ngày (theo đơn kiểm soát acid uric của bác sĩ)"
    if "bonasol" in n:
        return "Uống 1 ống/tuần lúc đói buổi sáng; giữ thẳng người ít nhất 30 phút sau uống"
    if _has_any(n, ("glucosamin", "khớp")):
        return "Uống 1 viên/lần x 2-3 lần/ngày trong hoặc sau bữa ăn"
    if _has_any(n, ("tiger balm", "dầu gió", "dầu cù là", "dầu mù u")):
        return "Thoa xoa bóp nhẹ vùng da/cơ đau nhức ngày 2-4 lần (không bôi vết thương hở)"

    # 10. Respiratory / Allergy / ENT / Oral gels
    if _has_any(n, ("chlorpheniramin", "alimemazin", "atilen", "thenadin", "promethazin")):
        return "Uống 1 viên (hoặc theo ml) x 1-2 lần/ngày; thận trọng buồn ngủ khi lái xe"
    if _has_any(n, ("telfor", "fexofenadin", "xonatrix", "loratadin", "ayale", "desloratadin", "cetirizin", "levocetirizin", "novafex")):
        if _has_any(n, ("siro", "5ml", "30ml", "60ml")):
            return "Uống 2,5-5ml/lần x 1 lần/ngày tùy theo độ tuổi của trẻ"
        if _has_any(n, ("120", "60")):
            return "Uống 1 viên/lần x 1-2 lần/ngày trước ăn với nước lọc"
        return "Người lớn & trẻ >=12 tuổi: uống 1 viên/lần/ngày"
    if _has_any(n, ("acetylcystein",)):
        return "Pha/uống 1 gói hoặc 1 viên x 3 lần/ngày sau ăn (uống nhiều nước)"
    if _has_any(n, ("ambroxol", "befabrol", "bromhexin")):
        return "Người lớn: uống 1 viên (hoặc 10ml) x 2-3 lần/ngày sau ăn"
    if _has_any(n, ("terpin", "cidetuss")):
        return "Người lớn: uống 1-2 viên/lần x 2-3 lần/ngày sau ăn"
    if _has_any(n, ("bảo thanh", "tanacol", "babycough", "siro ho", "prospan")):
        return "Lắc kỹ trước khi dùng: trẻ em 5ml/lần, người lớn 10-15ml/lần x 3 lần/ngày"
    if _has_any(n, ("strepsils", "zecacool", "prostamed", "euginga", "eugica", "viên ngậm")):
        return "Ngậm tan chậm 1 viên/lần, cách nhau 2-3 giờ (tối đa 6-8 viên/ngày)"
    if _has_any(n, ("nhiệt miệng", "kamizetap", "kaminzetad", "oralegic", "zenmitase", "dentanalgi")):
        return "Bôi/chấm nhẹ lên vùng niêm mạc miệng tổn thương 2-3 lần/ngày sau ăn"
    if _has_any(n, ("xịt họng", "xịt nhiệt miệng", "louis oral", "keo ong")):
        return "Xịt trực tiếp 2-3 nhát vào họng/miệng ngày 3-4 lần"
    if "ventolin" in n:
        return "Xịt hít 1-2 nhát khi khó thở hoặc theo phác đồ hen/COPD của bác sĩ"
    if "ống hít" in n:
        return "Đưa sát mũi hít nhẹ từng bên khi nghẹt mũi hoặc chóng mặt"

    # 11. Gastrointestinal
    if _has_any(n, ("omeprazol", "esomeprazol", "nexium", "pantoprazol", "rabeprazol", "lansoprazol", "vinxium", "zynadex", "fasthan")):
        return "Uống 1 viên/lần/ngày trước bữa ăn sáng 30-60 phút (nuốt nguyên viên)"
    if _has_any(n, ("phosphalugel", "gaviscon", "yumangel", "asigastrogit", "atirin", "golistin")):
        return "Uống 1 gói/lần x 2-3 lần/ngày sau ăn 1-2 giờ hoặc khi đau/ợ nóng"
    if _has_any(n, ("domperidon", "motilium", "itoprid")):
        return "Uống 1 viên/lần x 2-3 lần/ngày trước bữa ăn 15-30 phút"
    if _has_any(n, ("loperamid", "flamipio", "lopran")):
        return "Tiêu chảy cấp người lớn: uống 2 viên đầu, sau đó 1v mỗi lần đi lỏng (tối đa 8v/ngày)"
    if "berberin" in n:
        return "Người lớn: uống 2-4 viên/lần x 2-3 lần/ngày sau ăn (xem hàm lượng trên lọ)"
    if "oresol" in n:
        return "Pha đúng 1 gói với lượng nước sôi để nguội ghi trên gói, uống từng ngụm"
    if "smecta" in n:
        return "Pha 1 gói với 50ml nước, uống 2-3 gói/ngày sau hoặc giữa bữa ăn"
    if _has_any(n, ("biotic", "clausii", "enterogermina", "men vi sinh", "lactomin")):
        return "Lắc kỹ ống/pha gói uống 1-2 lần/ngày (cách kháng sinh ít nhất 2 giờ)"
    if _has_any(n, ("mebendazol", "albendazol", "fugacar", "giun")):
        return "Uống 1 viên liều duy nhất (có thể nhắc lại sau 6 tháng)"
    if _has_any(n, ("sorbitol", "duphalac", "lactulose")):
        return "Uống 1-2 gói buổi sáng lúc đói (hoặc hòa nước uống)"

    # 12. Eye / Ear / Nose
    if _has_any(n, ("avamys",)):
        return "Lắc đều, xịt 1-2 nhát mỗi bên mũi x 1 lần/ngày (theo đơn BS)"
    if _has_any(n, ("otrivin", "coldi b", "naphazolin", "otilin", "xylogen", "jazxylo", "elossy", "dophazolin")):
        return "Nhỏ/xịt 1-2 giọt (nhát) mỗi bên mũi x 2-3 lần/ngày (không dùng quá 5-7 ngày)"
    if _has_any(n, ("otipax", "xịt tai", "nhỏ tai", "otinax", "ileffexime tai")):
        return "Nghiêng đầu nhỏ/xịt 3-4 giọt vào tai bệnh x 2-3 lần/ngày"
    if _has_any(n, ("vrohto", "v.rohto", "refresh tears", "systane", "sanlein", "eyelight", "osla", "eyegel", "liposic", "sancoba", "kary uni", "hyranplus", "myovit", "greelux", "vismed", "tearbalan", "eyetamin")):
        return "Nhỏ 1-2 giọt vào mỗi mắt x 3-4 lần/ngày (hoặc khi mỏi, khô mắt)"
    if _has_any(n, ("cravit", "tobrex", "tobradex", "maxitrol", "oflovid", "flumetholon", "collydexa", "nemydexan", "neomezols", "tetracyclin 1%", "metobra", "tobidex", "alegysal", "hadocort", "mepoly", "polydexa", "gentamycin")):
        if _has_any(n, ("mỡ", "gel")):
            return "Tra một lớp mỏng thuốc mỡ vào kết mạc mắt 1-2 lần/ngày (buổi tối)"
        return "Nhỏ 1-2 giọt vào mắt/mũi bệnh x 3-4 lần/ngày (theo hướng dẫn/đơn BS)"
    if _has_any(n, ("xịt mũi", "xịt xoang", "mucome", "zenko", "softkids", "sinus", "efticol")):
        return "Xịt 1-2 nhát mỗi bên mũi x 2-3 lần/ngày; xì nhẹ làm sạch dịch mũi"

    # 13. Cardiovascular / Diabetes / Neurology / Urology
    if _has_any(n, ("atorvastatin", "rosuvastatin", "lipvar", "lipanthyl", "fenofibrat")):
        return "Uống 1 viên/lần/ngày vào buổi tối (theo đơn kiểm soát mỡ máu của BS)"
    if _has_any(n, ("bisoprolol", "concor", "amlodipin", "nifedipin", "losartan", "valsartan", "telmisartan", "irbesartan", "perindopril", "lisinopril", "enalapril", "lostad", "blosatin", "xarelto", "clopidogrel")):
        return "Uống 1 viên/lần/ngày vào buổi sáng đều đặn hằng ngày (theo đơn BS)"
    if _has_any(n, ("daflon", "daflavon", "phlebodia")):
        return "Uống 1-2 viên/ngày trong bữa ăn theo phác đồ suy tĩnh mạch/trĩ"
    if _has_any(n, ("kalium", "kali clorid")):
        return "Uống sau bữa ăn với nhiều nước theo chỉ định của bác sĩ"
    if _has_any(n, ("glucophage", "metformin", "glucovance", "janumet")):
        return "Uống 1 viên/lần x 1-2 lần/ngày trong hoặc ngay sau bữa ăn (theo đơn BS)"
    if _has_any(n, ("diamicron", "gliclazid", "glimepirid")):
        return "Uống 1 viên/lần/ngày ngay trước bữa ăn sáng (theo đơn BS)"
    if _has_any(n, ("berlthyrox", "levothyrox")):
        return "Uống 1 viên/ngày lúc đói buổi sáng (trước ăn 30-60 phút, theo đơn BS)"
    if "thyrozol" in n:
        return "Uống chia liều sau ăn với nhiều nước theo chỉ định nội tiết của BS"
    if _has_any(n, ("dimenhydrinat", "vomina")):
        return "Say tàu xe: uống 1 viên trước khởi hành 30 phút (có thể gây buồn ngủ)"
    if _has_any(n, ("flunarizin", "sibetinic")):
        return "Uống 1 viên/ngày vào buổi tối trước khi đi ngủ (theo đơn BS)"
    if _has_any(n, ("betaserc", "betahistin")):
        return "Uống 1 viên/lần x 2-3 lần/ngày trong hoặc sau bữa ăn (theo đơn BS)"
    if _has_any(n, ("cinnarizin", "stugeron")):
        return "Rối loạn tiền đình: uống 1 viên/lần x 2-3 lần/ngày sau ăn"
    if _has_any(n, ("piracetam", "mekotropyl", "agicetam", "citicolin", "citi 500", "methycoban", "lyrica", "neurontin")):
        return "Uống 1 viên/lần x 1-2 lần/ngày theo chỉ định thần kinh của bác sĩ"
    if _has_any(n, ("sildenafil", "viagra", "tadalafil", "ciafil", "adagrin", "sife", "loxmen", "adenafil")):
        return "Nam giới trưởng thành: uống 1 viên trước quan hệ 30-60 phút (tối đa 1v/ngày)"
    if _has_any(n, ("xatral", "avodart", "dutased", "tamsulosin")):
        return "Uống 1 viên/lần/ngày sau bữa ăn cùng giờ, nuốt nguyên viên (theo đơn BS)"

    # 14. Dermatology & Topical creams
    if _has_any(n, ("klenzit", "azanex", "adapalene", "maxxacne", "hidem derma")):
        return "Rửa mặt sạch lau khô, chấm/bôi lớp mỏng lên vùng mụn 1 lần buổi tối"
    if _has_any(n, ("biafine", "bepanthen", "panthenol", "kẽm oxyd", "hồ nước", "kutieskin")):
        return "Làm sạch vùng da, thoa nhẹ lớp mỏng 2-3 lần/ngày (chỉ dùng ngoài da)"
    if cat == "da liễu" or _has_any(n, ("fucidin", "fucicort", "gentrisone", "silkron", "silkeron", "flucinar", "bactronil", "atimu", "derimucin", "tacropic", "momate", "fucidin", "gentridecme", "hirudoid", "dibetalic", "soslac", "trangala", "bantet", "neutasol")):
        if _has_any(n, ("acnotin", "isotretinoin")):
            return "Uống 1 viên/lần x 1-2 lần/ngày trong bữa ăn theo đơn da liễu BS"
        return "Rửa sạch lau khô, bôi lớp mỏng vùng da tổn thương 1-2 lần/ngày (tránh mắt)"

    # 15. Vitamins, Supplements, Cosmetics
    if cat == "dược mỹ phẩm" or pt == "cosmetic":
        if _has_any(n, ("sữa rửa mặt", "sữa tắm", "tắm gội", "cetaphil", "lactacyd", "wash")):
            return "Làm ướt da, thoa massage nhẹ nhàng rồi xả sạch lại bằng nước"
        if _has_any(n, ("lipice", "son dưỡng")):
            return "Thoa đều lên môi 2-3 lần/ngày hoặc khi môi khô nứt nẻ"
        if _has_any(n, ("chống nắng", "sunscreen")):
            return "Thoa đều lên da trước khi ra nắng 15-20 phút, thoa lại sau 2-3 giờ"
        return "Làm sạch vùng da cần chăm sóc, thoa lớp mỏng ngày 1-2 lần"

    if cat == "vitamin & tpcn" or pt == "tpcn":
        if _has_any(n, ("canxi", "calcium", "k2d3", "vitabon", "d3", "ostelin")):
            return "Uống/nhỏ buổi sáng hoặc trưa ngay sau bữa ăn theo liều ghi trên hộp"
        if _has_any(n, ("fero", "sắt", "ferrovit", "tardyferon", "obimin", "bổ máu")):
            return "Uống 1 viên/ống/ngày trước ăn 1 giờ hoặc sau ăn 2 giờ (tránh uống cùng sữa/canxi)"
        if _has_any(n, ("giải độc gan", "boganic", "silymarin", "methionin")):
            return "Uống 1-2 viên/lần x 2 lần/ngày sau bữa ăn"
        if _has_any(n, ("trà", "slimutea")):
            return "Hãm 1 túi lọc với 150-200ml nước sôi 3-5 phút rồi uống ấm"
        if _has_any(n, ("kẹo", "ngậm")):
            return "Ngậm tan chậm 1 viên/lần khi cần (theo hướng dẫn trên bao bì)"
        return "Uống 1-2 viên/ống/gói mỗi ngày sau bữa ăn (hoặc theo độ tuổi trên nhãn)"

    # 16. Generic fallbacks by unit/form/prescription status
    if u == "tuýp" or _has_any(n, ("gel", "cream", "kem ", "mỡ ")):
        return "Làm sạch lau khô, bôi lớp mỏng lên vùng cần điều trị 1-2 lần/ngày"
    if pt == "rx":
        return "Uống/dùng theo đúng liều chỉ định trên đơn của bác sĩ"
    if u in ("chai", "lọ") and _has_any(n, ("ml", "siro", "dung dịch")):
        return "Lắc đều, uống đúng lượng ml theo độ tuổi ghi trên nhãn (sau ăn)"
    return "Người lớn: uống 1 viên/lần x 1-2 lần/ngày sau ăn (đọc kỹ hướng dẫn trước khi dùng)"
