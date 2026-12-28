"""Encrypted, redacted fictional handover PDF. Never fall back to plaintext."""
from io import BytesIO
import secrets
from decimal import Decimal
from .ledger import num

def available():
    try:
        from reportlab.pdfgen import canvas
        from reportlab.pdfbase.cidfonts import UnicodeCIDFont
        from pypdf import PdfReader,PdfWriter
        from cryptography.hazmat.primitives.ciphers import Cipher
        return True
    except ImportError:return False

def encrypted_pdf(snapshot,password):
    if not available():raise ValueError("PDF 加密元件未安裝，不會匯出未加密文件")
    if not isinstance(password,str) or not 12<=len(password)<=64 or not password.isascii() or any(ord(c)<33 or ord(c)>126 for c in password):
        raise ValueError("請使用 12–64 個可列印 ASCII 字元的獨立密語（不含空格）")
    from reportlab.pdfgen import canvas
    from reportlab.pdfbase import pdfmetrics
    from reportlab.pdfbase.cidfonts import UnicodeCIDFont
    from reportlab.lib.pagesizes import A4
    from pypdf import PdfReader,PdfWriter
    raw=BytesIO();pdf=canvas.Canvas(raw,pagesize=A4);pdf.setTitle("Wealth OS Fictional Handover")
    pdfmetrics.registerFont(UnicodeCIDFont("MSung-Light"))
    width,height=A4;y=height-50
    def line(text,header=False):
        nonlocal y
        # CJK-width conservative chunking; only fixed labels/normalized amounts.
        chunks=[text[i:i+38] for i in range(0,len(text),38)] or [""]
        for chunk in chunks:
            if y<55:
                pdf.showPage();y=height-50
            pdf.setFont("MSung-Light",14 if header else 11)
            pdf.drawString(42,y,chunk);y-=23 if header else 17
    def money(x):return "待核對" if x is None else "NT$ "+format(Decimal(x),",.0f")
    line("家庭緊急交接快照（虛構封測）",True)
    line("生成日期："+snapshot["date"])
    line("僅供演練。非授權文件、非正式資產證明。")
    line("不含帳密、真實帳號、完整保單或聯絡資料。")
    line("一、資產與負債",True)
    line("登記資產毛額："+money(snapshot["gross"]))
    line("登記淨資產："+money(snapshot["net"]))
    line("登記負債："+money(snapshot["debt"]))
    line("估值日期："+str(snapshot["oldest"] or "待核對")+" 至 "+str(snapshot["newest"] or "待核對"))
    line("券商登記帳戶："+str(snapshot["account_count"])+" 筆")
    for a in snapshot["accounts"]:line(a)
    line("登記負債："+str(snapshot["loan_count"])+" 筆（至多列25筆）")
    for loan in snapshot["loans"]:
        line(loan["alias"]+"｜"+loan["type"]+"｜"+loan["date"])
        line("本金 "+money(loan["balance"])+"；月繳 "+money(loan["monthly"]))
    line("二、質押應急核對程序",True)
    line("登記質押負債："+str(snapshot["pledge_count"])+" 筆")
    line("最弱已核對維持率："+("待核對" if snapshot["weakest"] is None else format(Decimal(snapshot["weakest"]),".1f")+"%"))
    line("先向券商查證契約、最新維持率及期限。")
    line("核對可動用資金與家庭必要支出，請勿自動交易。")
    line("三、保單與家庭風險",True)
    line("已登記保單："+str(snapshot["policy_count"])+" 筆")
    line("待核對保單："+str(snapshot["pending_insurance"])+" 筆")
    for a in snapshot["policy_aliases"]:line(a)
    line("保單正本及理賠窗口：由家人離線核對。")
    line("四、緊急交接路徑",True)
    line("先確認家庭安全，再由合法授權人核對帳戶。")
    line("聯絡銀行、券商、保險公司與專業人士。")
    line("此 PDF 不提供登入密碼，也不授予任何權限。")
    pdf.save();raw.seek(0)
    writer=PdfWriter(clone_from=PdfReader(raw))
    # Separate unpredictable owner password; AES-256 only, never RC4 or plaintext.
    writer.encrypt(user_password=password,owner_password=secrets.token_urlsafe(32),algorithm="AES-256")
    out=BytesIO();writer.write(out);data=out.getvalue()
    check=PdfReader(BytesIO(data))
    if not check.is_encrypted:raise ValueError("加密驗證失敗，不匯出文件")
    return data
