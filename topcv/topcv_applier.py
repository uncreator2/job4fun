import asyncio
from datetime import datetime, timezone, timedelta
import json
import os
import random
import re
import sys
import unicodedata
from playwright.async_api import async_playwright
from playwright_stealth import Stealth
from proxy_utils import get_proxy_config

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
COOKIES_FILE = os.path.join(BASE_DIR, "topcv_cookies.json")
SESSION_JOBS_FILE = os.path.join(BASE_DIR, "session_extracted_jobs.txt")
HISTORY_TXT = os.path.join(BASE_DIR, "extracted_jobs_history.txt")
APPLIED_HISTORY_TXT = os.path.join(BASE_DIR, "applied_jobs_history.txt")
APPLIED_HISTORY_JSON = os.path.join(BASE_DIR, "applied_jobs_history.json")
ERRORS_DIR = os.path.join(BASE_DIR, "errors")

def get_vn_today_str() -> str:
    vn_tz = timezone(timedelta(hours=7))
    return datetime.now(vn_tz).strftime("%Y-%m-%d")

def get_limit_flag_path(date_str: str = None) -> str:
    if not date_str:
        date_str = get_vn_today_str()
    return os.path.join(BASE_DIR, f"topcv_daily_limit_{date_str}.flag")

def is_topcv_daily_limited():
    today = get_vn_today_str()
    cooldown_file = os.path.join(BASE_DIR, "topcv_daily_limit_cooldown.flag")
    if os.path.exists(cooldown_file):
        try:
            with open(cooldown_file, "r", encoding="utf-8") as f:
                content = json.load(f)
            until_date = content.get("cooldown_until", "")
            if until_date and today < until_date:
                return True, content.get("reason", f"TopCV tạm khóa ứng tuyển đến {until_date}.")
        except Exception:
            pass

    flag_file = get_limit_flag_path(today)
    if os.path.exists(flag_file):
        try:
            with open(flag_file, "r", encoding="utf-8") as f:
                content = json.load(f)
            return True, content.get("reason", "Tài khoản có dấu hiệu bất thường, giới hạn nộp trong ngày.")
        except Exception:
            return True, "Cờ giới hạn ngày TopCV đang kích hoạt."
    return False, None

def mark_topcv_daily_limited(reason: str = "Tài khoản của bạn có dấu hiệu bất thường, vui lòng quay lại ứng tuyển vào ngày mai"):
    today = get_vn_today_str()
    flag_file = get_limit_flag_path(today)
    data = {
        "platform": "topcv",
        "date": today,
        "timestamp": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
        "reason": reason
    }
    try:
        with open(flag_file, "w", encoding="utf-8") as f:
            json.dump(data, f, ensure_ascii=False, indent=2)
        log(f"🛑 [TOPCV LIMIT] Đã ghi nhận cờ khoá giới hạn TopCV ngày {today}: {flag_file}")
    except Exception as e:
        log(f"[!] Warning khi ghi cờ giới hạn TopCV: {e}")

    m_until = re.search(r"(\d{2})/(\d{2})/(\d{4})", reason or "")
    if m_until:
        dd, mm, yyyy = m_until.groups()
        cooldown_until = f"{yyyy}-{mm}-{dd}"
        cooldown_file = os.path.join(BASE_DIR, "topcv_daily_limit_cooldown.flag")
        try:
            with open(cooldown_file, "w", encoding="utf-8") as f:
                json.dump({**data, "cooldown_until": cooldown_until}, f, ensure_ascii=False, indent=2)
            log(f"🛑 [TOPCV COOLDOWN] Đã ghi nhận khoá hạn mức TopCV đến ngày {cooldown_until}: {cooldown_file}")
        except Exception as e:
            log(f"[!] Warning khi ghi cờ cooldown TopCV: {e}")

# Candidate Profile (from N.P.H.H - QUANTUM OPERATIONS DOSSIER_VIE.pdf)
CANDIDATE = {
    "name": "Nguyễn Phú Hoàng Hà",
    "short_name": "Hoàng Hà",
    "phone": "0947.192.378",
    "email": "nphoangha@gmail.com",
    "core_title": "Giám đốc Quản lý Phát triển & Quy trình Kinh doanh",
    "experience_years": "hơn 8 năm"
}

def log(msg):
    print(msg, flush=True)

def normalize_text(text: str) -> str:
    if not text:
        return ""
    text = text.lower().strip()
    text = unicodedata.normalize("NFD", text)
    text = re.sub(r"[\u0300-\u036f]", "", text)
    return text.replace("đ", "d")

def generate_tailored_cover_letter(job_title: str, company_name: str, job_desc: str = "") -> str:
    norm_title = normalize_text(job_title)
    norm_desc = normalize_text(job_desc)
    combined = norm_title + " " + norm_desc

    # Phân loại chuyên môn phù hợp nhất
    if any(k in combined for k in ["san thuong mai", "tmdt", "ecommerce", "shopee", "tiktok", "lazada", "online"]):
        focus_domain = "quản trị và phát triển kênh Thương mại điện tử (Shopee, TikTok Shop, B2C/B2B)"
        highlight_skill = "xây dựng quy trình tiếp thị số năng động, tối ưu hóa tỷ lệ chuyển đổi và quản lý vận hành gian hàng đa kênh"
    elif any(k in combined for k in ["nuoc ngoai", "quoc te", "global", "export", "xuat khau", "fdi", "xuyen bien gioi"]):
        focus_domain = "kinh doanh quốc tế và phát triển đối tác chiến lược xuyên biên giới"
        highlight_skill = "chỉ đạo các thỏa thuận triệu đô, tối ưu hóa tỷ lệ thâm nhập thị trường mục tiêu và điều phối kênh phân phối toàn cầu"
    elif any(k in combined for k in ["giam doc", "director", "truong phong", "head", "quan ly", "manager", "leader"]):
        focus_domain = "hoạch định chiến lược kinh doanh và tái cấu trúc quy trình vận hành"
        highlight_skill = "dẫn dắt đội ngũ tinh gọn, tự động hóa quy trình quản lý khách hàng và thúc đẩy doanh số bền vững"
    else:
        focus_domain = "phát triển kinh doanh và quản lý tài khoản doanh nghiệp chiến lược (Key Account Management)"
        highlight_skill = "mở rộng tệp khách hàng đối tác lớn, hợp lý hóa biểu phí ngân sách và kiến tạo dòng tiền tăng trưởng"

    letter = (
        f"Kính gửi Quý Nhà tuyển dụng {company_name or 'Quý Công ty'},\n\n"
        f"Tôi là {CANDIDATE['short_name']}. Với {CANDIDATE['experience_years']} kinh nghiệm chuyên sâu trong {focus_domain}, "
        f"tôi rất quan tâm và tự tin đáp ứng xuất sắc các mục tiêu của vị trí {job_title}.\n\n"
        f"Thế mạnh nổi bật của tôi là {highlight_skill}, kết hợp khả năng chuẩn hóa quy trình và ứng dụng công nghệ để nâng cao hiệu suất làm việc. "
        f"Tôi đã đính kèm hồ sơ chi tiết và rất mong có cơ hội trao đổi trực tiếp cùng Quý công ty.\n\n"
        f"Trân trọng,\n"
        f"{CANDIDATE['name']} - {CANDIDATE['phone']}"
    )
    return letter

def load_applied_history():
    applied_set = set()
    applied_dict = {}

    if os.path.exists(APPLIED_HISTORY_TXT):
        try:
            with open(APPLIED_HISTORY_TXT, "r", encoding="utf-8") as f:
                applied_set = {line.strip() for line in f if line.strip()}
        except Exception:
            pass

    if os.path.exists(APPLIED_HISTORY_JSON):
        try:
            with open(APPLIED_HISTORY_JSON, "r", encoding="utf-8") as f:
                applied_dict = json.load(f)
                for k in applied_dict.keys():
                    applied_set.add(k)
        except Exception:
            pass

    return applied_set, applied_dict

def save_applied_record(applied_dict, job_url, title, company, letter, proof_path=""):
    applied_dict[job_url] = {
        "job_url": job_url,
        "title": title,
        "company": company,
        "applied_at": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
        "cover_letter": letter,
        "proof_screenshot": proof_path
    }
    with open(APPLIED_HISTORY_JSON, "w", encoding="utf-8") as f:
        json.dump(applied_dict, f, indent=2, ensure_ascii=False)

    with open(APPLIED_HISTORY_TXT, "a", encoding="utf-8") as f:
        f.write(job_url + "\n")

async def save_error(page, job_url: str, error_type: str, details: str = ""):
    try:
        os.makedirs(ERRORS_DIR, exist_ok=True)
        clean_id = re.search(r"/(\d+)\.html", job_url)
        id_str = clean_id.group(1) if clean_id else str(random.randint(1000, 9999))
        timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
        prefix = f"error_{id_str}_{timestamp}"

        screenshot_rel = ""
        screenshot_path = os.path.join(ERRORS_DIR, f"{prefix}.png")
        html_path = os.path.join(ERRORS_DIR, f"{prefix}.html")
        ray_id = ""
        if page:
            try:
                await page.screenshot(path=screenshot_path)
                screenshot_rel = f"{prefix}.png"
            except Exception:
                screenshot_rel = ""
            try:
                content = await page.content()
                with open(html_path, "w", encoding="utf-8") as hf:
                    hf.write(content)
                m_ray = re.search(r"Cloudflare Ray ID:\s*<[^>]+>([a-f0-9]+)<", content, re.I)
                if not m_ray:
                    m_ray = re.search(r"Ray ID:\s*([a-f0-9]+)", content, re.I)
                if m_ray:
                    ray_id = m_ray.group(1)
            except Exception:
                pass

        json_path = os.path.join(ERRORS_DIR, f"{prefix}.json")
        data = {
            "job_url": job_url,
            "timestamp": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
            "error_type": error_type,
            "details": str(details),
            "ray_id": ray_id,
            "screenshot": screenshot_rel,
            "html_dump": f"{prefix}.html" if os.path.exists(html_path) else ""
        }
        with open(json_path, "w", encoding="utf-8") as f:
            json.dump(data, f, indent=2, ensure_ascii=False)

        log(f"📁 [ERRORS FOLDER] Đã ghi lại nhật ký lỗi tại: {json_path}")
        return json_path
    except Exception as err:
        log(f"[!] Warning save_error: {err}")
        return None

async def inject_cookies(context):
    raw_cookies_env = os.environ.get("COOKIES", "").strip()
    env_cookies = []
    if raw_cookies_env:
        try:
            env_cookies = json.loads(raw_cookies_env)
        except Exception:
            pass

    file_cookies = []
    if os.path.exists(COOKIES_FILE):
        try:
            with open(COOKIES_FILE, "r", encoding="utf-8") as f:
                file_cookies = json.load(f)
        except Exception:
            pass

    def _session_exp(clist):
        for c in (clist or []):
            if isinstance(c, dict) and c.get("name") == "topcv_session":
                return float(c.get("expires") or c.get("expirationDate") or 0)
        return 0.0

    raw_cookies = file_cookies if _session_exp(file_cookies) >= _session_exp(env_cookies) else env_cookies
    if raw_cookies:
        try:
            with open(COOKIES_FILE, "w", encoding="utf-8") as f:
                json.dump(raw_cookies, f, indent=2, ensure_ascii=False)
            formatted = []
            for c in raw_cookies:
                item = {
                    "name": c["name"],
                    "value": c["value"],
                    "domain": c.get("domain", ".topcv.vn"),
                    "path": c.get("path", "/")
                }
                if "httpOnly" in c:
                    item["httpOnly"] = bool(c["httpOnly"])
                if "secure" in c:
                    item["secure"] = bool(c["secure"])
                exp = c.get("expires") or c.get("expirationDate")
                if exp:
                    try:
                        item["expires"] = float(exp)
                    except Exception:
                        pass
                ss_raw = str(c.get("sameSite", "")).lower()
                if ss_raw == "strict":
                    item["sameSite"] = "Strict"
                elif ss_raw == "lax":
                    item["sameSite"] = "Lax"
                elif ss_raw in ("none", "no_restriction"):
                    item["sameSite"] = "None"
                formatted.append(item)
            await context.add_cookies(formatted)
            log(f"[*] Đã nạp {len(formatted)} cookies mới nhất vào phiên TopCV.")
            return True
        except Exception as e:
            log(f"[!] Lỗi nạp cookies: {e}")
    return False

async def verify_and_ensure_login(page, context, force_relogin=False):
    log("\n==================================================")
    log("🔍 KIỂM TRA & XÁC THỰC TRẠNG THÁI ĐĂNG NHẬP")
    log("==================================================")

    if not force_relogin:
        try:
            # Check context cookies first
            cookies = await context.cookies()
            has_session = any(c.get("name") in ["topcv_session", "sso_token"] and c.get("value") for c in cookies)

            # Probe candidate history page directly
            await page.goto("https://www.topcv.vn/lich-su-ung-tuyen", wait_until="domcontentloaded", timeout=30000)
            await asyncio.sleep(2.0)

            # If not logged in, TopCV automatically redirects to /login
            if "/login" not in page.url and ("lich-su-ung-tuyen" in page.url or "topcv.vn" in page.url):
                log("✅ XÁC NHẬN ĐĂNG NHẬP: Ứng viên Nguyễn Phú Hoàng Hà đã đăng nhập hợp lệ (Session active).")
                return True
        except Exception as e:
            log(f"[!] Warning probe login: {e}")

    log("⚠️ Phát hiện chưa đăng nhập hoặc phiên đã hết hạn. Đang tiến hành tự động đăng nhập lại...")
    email = os.environ.get("TOPCV_EMAIL", "").strip()
    password = os.environ.get("TOPCV_PASSWORD", "").strip()
    raw_env_txt = os.environ.get("ENV_TXT", "").strip()
    if raw_env_txt and (not email or not password):
        lines = [l.strip() for l in raw_env_txt.splitlines() if l.strip()]
        if len(lines) >= 2:
            email = email or lines[0]
            password = password or lines[1]

    if not email or not password:
        env_path = os.path.join(BASE_DIR, "env.txt")
        if os.path.exists(env_path):
            try:
                with open(env_path, "r", encoding="utf-8") as f:
                    lines = [l.strip() for l in f if l.strip()]
                    if len(lines) >= 2:
                        email = email or lines[0]
                        password = password or lines[1]
            except Exception:
                pass

    if not email or not password:
        log("❌ Không tìm thấy thông tin tài khoản trong ENV_TXT để tự động đăng nhập!")
        return False

    log(f"🔑 Tự động đăng nhập vào TopCV bằng tài khoản: {email}...")
    try:
        await page.goto("https://www.topcv.vn/login", wait_until="domcontentloaded", timeout=35000)
        await asyncio.sleep(2.0)

        # Dismiss cookie banner if present
        try:
            cookie_btn = page.locator("button:has-text('Chấp nhận tất cả')").first
            if await cookie_btn.count() > 0 and await cookie_btn.is_visible():
                await cookie_btn.click()
                await asyncio.sleep(0.5)
        except Exception:
            pass

        # TopCV now hides email/password inputs behind "Đăng nhập bằng Email" button
        try:
            email_mode_btn = page.locator("button:has-text('Đăng nhập bằng Email'), a:has-text('Đăng nhập bằng Email')").first
            if await email_mode_btn.count() > 0 and await email_mode_btn.is_visible():
                await email_mode_btn.click()
                await asyncio.sleep(1.5)
        except Exception:
            pass

        email_sel = "input[name='email']:not([type='hidden']), input[type='email']"
        await page.wait_for_selector(email_sel, state="visible", timeout=10000)
        await page.fill(email_sel, email)
        await page.fill("input[name='password']:not([type='hidden']), input[type='password']", password)
        await asyncio.sleep(1.0)
        await page.click("button.btn-sign, button[type='submit']")
        await asyncio.sleep(5.0)

        # Kiểm tra xem đã thực sự thoát khỏi trang /login chưa
        if "/login" not in page.url:
            new_cookies = await context.cookies()
            with open(COOKIES_FILE, "w", encoding="utf-8") as f:
                json.dump(new_cookies, f, indent=2, ensure_ascii=False)
            log("🎉 Tự động đăng nhập lại thành công! Đã làm mới session cookies.")
            return True
        else:
            log(f"⚠️ Vẫn đang ở trang đăng nhập ({page.url}) — có thể bị chặn bởi reCAPTCHA trên runner.")
            await save_error(page, page.url, "LOGIN_FAILED", "Vẫn ở trang /login sau khi submit")
            return False
    except Exception as e:
        log(f"❌ Lỗi tự động đăng nhập lại: {e}")
        await save_error(page, page.url, "LOGIN_EXCEPTION", str(e))
        return False

async def sync_topcv_applied_history(page, applied_set, applied_dict):
    log("\n==================================================")
    log("🔄 ĐỒNG BỘ LỊCH SỬ ỨNG TUYỂN TỪ TOPCV")
    log("==================================================")
    try:
        await page.goto("https://www.topcv.vn/lich-su-ung-tuyen", wait_until="domcontentloaded", timeout=30000)
        await asyncio.sleep(2.5)

        applied_urls = await page.evaluate("""() => {
            const links = Array.from(document.querySelectorAll("a[href*='/viec-lam/'], a[href*='/brand/']")).map(a => a.href);
            return Array.from(new Set(links.map(l => l.split('?')[0].split('#')[0])));
        }""")

        new_synced = 0
        for u in applied_urls:
            clean_u = u.strip()
            if clean_u and clean_u not in applied_set:
                applied_set.add(clean_u)
                save_applied_record(applied_dict, clean_u, "Đã ứng tuyển trước đó", "", "Đồng bộ từ TopCV Lịch sử ứng tuyển", "")
                new_synced += 1

        log(f"✅ Đã đồng bộ thêm {new_synced} việc làm đã nộp từ trước trên TopCV vào sổ cái.")
        log(f"📚 Tổng số việc làm đã ứng tuyển ghi nhận hiện tại: {len(applied_set)}")
    except Exception as e:
        log(f"[!] Warning sync applied history: {e}")

async def apply_to_single_job(page, job_url: str, dry_run: bool = False) -> dict:
    log(f"\n==================================================")
    log(f"🎯 BẮT ĐẦU XỬ LÝ ỨNG TUYỂN: {job_url}")
    log(f"==================================================")

    try:
        await page.goto(job_url, wait_until="domcontentloaded", timeout=35000)
        await asyncio.sleep(2.5)
    except Exception as e:
        log(f"[!] Lỗi tải trang việc làm: {e}")
        await save_error(page, job_url, "PAGE_LOAD_ERROR", str(e))
        return {"status": "ERROR", "reason": f"Page load error: {e}"}

    # 1. Kiểm tra nếu URL bị chuyển hướng về trang chủ (dấu hiệu tin hết hạn/bị gỡ)
    current_url = page.url
    if current_url.rstrip("/") == "https://www.topcv.vn" or ("/viec-lam/" not in current_url and "/tuyen-dung/" not in current_url):
        log("ℹ️ Tin tuyển dụng này đã hết hạn hoặc bị gỡ (TopCV tự động chuyển hướng về trang chủ).")
        await save_error(page, job_url, "EXPIRED_REDIRECT_HOMEPAGE", "Tin đã hết hạn hoặc bị xóa, TopCV tự động redirect về trang chủ")
        return {"status": "EXPIRED", "title": "Tin hết hạn / Chuyển hướng trang chủ"}

    # 2. Kiểm tra xem có bị Cloudflare chặn hoặc challenge không
    for _ in range(3):
        is_cf = await page.evaluate("document.body.innerText.includes('Sorry, you have been blocked') || document.body.innerText.includes('Just a moment...')")
        if not is_cf:
            break
        log("⏳ Phát hiện trang chờ Cloudflare, đang chờ giải mã (3s)...")
        await asyncio.sleep(3.0)

    # 3. Trích xuất thông tin việc làm từ trang
    job_info = await page.evaluate("""() => {
        const titleEl = document.querySelector('h1.job-detail__info--title, .job-detail-info h1, h1');
        const compEl = document.querySelector('.company-name, .company-title, a.company');
        const descEl = document.querySelector('.job-description, #job-description, .job-data');
        const applyBtns = Array.from(document.querySelectorAll('a.btn-apply, button.btn-apply, a.open-apply-modal, a.btn-apply-job, .btn-action-job.btn-apply, .box-apply .btn, a[href*="#modal-apply"]'));
        
        const bodyText = document.body ? document.body.innerText : "";
        const bodyTextLower = bodyText.toLowerCase();

        // Danh sách từ khóa thể hiện ĐÃ ỨNG TUYỂN hoặc ỨNG TUYỂN LẠI (Re-apply)
        const reapplyKeywords = [
            "ứng tuyển lại", "nộp lại", "nộp đơn lại", "nộp lại hồ sơ",
            "re-apply", "reapply", "cập nhật hồ sơ", "gửi lại hồ sơ"
        ];
        const alreadyAppliedKeywords = [
            "đã ứng tuyển", "đã nộp đơn", "đã nộp hồ sơ", "đã gửi hồ sơ",
            "applied", "application submitted"
        ];

        let isReapply = false;
        let isAlreadyApplied = false;
        let matchedReason = "";

        // Kiểm tra chi tiết trên từng nút nộp đơn và khung hành động ứng tuyển (TUYỆT ĐỐI KHÔNG quét toàn bộ bodyText vì thanh menu trên cùng luôn có chữ 'Việc làm đã ứng tuyển')
        const actionBox = document.querySelector('.box-apply-current, .job-detail__information-detail--actions, .box-apply');
        const actionBoxText = actionBox ? (actionBox.innerText || "").toLowerCase() : "";

        for (const b of applyBtns) {
            const txt = (b.innerText || "").trim().toLowerCase();
            for (const kw of reapplyKeywords) {
                if (txt.includes(kw)) {
                    isReapply = true;
                    matchedReason = `Nút ứng tuyển có nhãn: '${b.innerText.trim()}'`;
                    break;
                }
            }
            for (const kw of alreadyAppliedKeywords) {
                if (txt.includes(kw)) {
                    isAlreadyApplied = true;
                    matchedReason = `Nút ứng tuyển có nhãn: '${b.innerText.trim()}'`;
                    break;
                }
            }
        }
        if (!isReapply && !isAlreadyApplied && actionBoxText) {
            for (const kw of ["ứng tuyển lại", "bạn đã ứng tuyển", "đã nộp hồ sơ cho công việc này"]) {
                if (actionBoxText.includes(kw)) {
                    isAlreadyApplied = true;
                    matchedReason = `Khung ứng tuyển hiển thị: '${kw}'`;
                    break;
                }
            }
        }

        // Tìm nút Ứng tuyển nguyên bản (HỢP LỆ): Phải chứa "ứng tuyển" / "nộp" NHƯNG KHÔNG chứa "lại", "đã", "reapply"
        const validApplyBtn = applyBtns.find(b => {
            const txt = (b.innerText || "").trim().toLowerCase();
            const hasAction = txt.includes('ứng tuyển') || txt.includes('nộp');
            const hasForbidden = txt.includes('lại') || txt.includes('đã') || txt.includes('reapply') || txt.includes('re-apply') || txt.includes('cập nhật');
            return hasAction && !hasForbidden && b.offsetWidth > 0 && b.offsetHeight > 0;
        });

        const isLoggedOut = bodyText.includes('Đăng nhập để ứng tuyển') || applyBtns.some(b => (b.innerText || '').includes('Đăng nhập'));
        const isBlocked = bodyText.includes('Sorry, you have been blocked') || bodyText.includes('Just a moment...');
        const lowerBody = bodyText.toLowerCase();
        const isQuotaLimited = lowerBody.includes('bạn đã đạt giới hạn ứng tuyển') || lowerBody.includes('việc làm trong 30 ngày gần nhất');
        const limitLines = bodyText.split('\\n').filter(l => {
            const ll = l.toLowerCase();
            return ll.includes('giới hạn ứng tuyển') || ll.includes('30 ngày gần nhất') || ll.includes('tiếp tục ứng tuyển từ ngày');
        });

        return {
            title: titleEl ? titleEl.innerText.trim() : document.title,
            company: compEl ? compEl.innerText.trim() : '',
            description: descEl ? descEl.innerText.slice(0, 800) : '',
            hasApplyBtn: !!validApplyBtn,
            applyBtnText: validApplyBtn ? validApplyBtn.innerText.trim() : '',
            alreadyApplied: isAlreadyApplied || isReapply,
            isReapply: isReapply,
            matchedReason: matchedReason,
            isLoggedOut: !!isLoggedOut,
            isBlocked: isBlocked,
            isQuotaLimited: isQuotaLimited,
            limitMessage: limitLines.map(l => l.trim()).join(' ')
        };
    }""")

    if job_info.get("isBlocked"):
        log("⏳ Phát hiện màn hình Cloudflare, tạm dừng 3.5s và thử tải lại trang...")
        await asyncio.sleep(3.5)
        try:
            await page.reload(wait_until="domcontentloaded", timeout=30000)
            await asyncio.sleep(2.5)
            job_info = await page.evaluate("""() => {
                const titleEl = document.querySelector('h1.job-detail__info--title, .job-detail-info h1, h1');
                const compEl = document.querySelector('.company-name, .company-title, a.company');
                const descEl = document.querySelector('.job-description, #job-description, .job-data');
                const applyBtns = Array.from(document.querySelectorAll('a.btn-apply, button.btn-apply, a.open-apply-modal, a.btn-apply-job, .btn-action-job.btn-apply, .box-apply .btn, a[href*="#modal-apply"]'));
                const bodyText = document.body ? document.body.innerText : "";
                const isLoggedOut = bodyText.includes('Đăng nhập để ứng tuyển') || applyBtns.some(b => (b.innerText || '').includes('Đăng nhập'));
                const isBlocked = bodyText.includes('Sorry, you have been blocked') || bodyText.includes('Just a moment...');
                return {
                    title: titleEl ? titleEl.innerText.trim() : document.title,
                    company: compEl ? compEl.innerText.trim() : '',
                    description: descEl ? descEl.innerText.slice(0, 800) : '',
                    hasApplyBtn: applyBtns.length > 0,
                    isLoggedOut: !!isLoggedOut,
                    isBlocked: isBlocked
                };
            }""")
            if not job_info.get("isBlocked"):
                log("✅ Cloudflare đã giải tỏa sau khi tải lại!")
        except Exception as e:
            log(f"⚠️ Thử tải lại sau Cloudflare gặp lỗi: {e}")

    if job_info.get("isBlocked"):
        log("❌ Cloudflare chặn truy cập vào URL này trên IP runner.")
        await save_error(page, job_url, "CF_BLOCKED", "Bị chặn bởi Cloudflare WAF")
        return {"status": "CF_BLOCKED", "title": job_info["title"]}

    log(f"📋 Vị trí: {job_info['title']}")
    log(f"🏢 Công ty: {job_info['company']}")

    if job_info.get("isLoggedOut"):
        log("⚠️ Phát hiện trạng thái chưa đăng nhập trên trang này ('Đăng nhập để ứng tuyển')! Đang tự động đăng nhập lại...")
        relogin_ok = await verify_and_ensure_login(page, page.context, force_relogin=True)
        if relogin_ok:
            log(f"🔄 Đang tải lại tin tuyển dụng sau khi đăng nhập: {job_url}")
            await page.goto(job_url, wait_until="domcontentloaded", timeout=35000)
            await asyncio.sleep(2.5)

    if job_info.get("alreadyApplied"):
        reason = job_info.get("matchedReason") or "Đã ứng tuyển trước đó hoặc xuất hiện nút 'Ứng tuyển lại'"
        log(f"ℹ️ [BỎ QUA KHÔNG NỘP LẠI] Việc làm này ĐÃ TỪNG ỨNG TUYỂN trên TopCV ({reason}).")
        log("🛡️  Tuyệt đối KHÔNG click nút 'Ứng tuyển lại' (Re-apply) để tránh bị sàn phát hiện hành vi spam.")
        return {"status": "ALREADY_APPLIED", "title": job_info["title"], "reason": reason}

    if job_info.get("isQuotaLimited"):
        limit_msg = job_info.get("limitMessage") or "Bạn đã đạt giới hạn ứng tuyển TopCV (200 việc làm / 30 ngày)"
        log(f"🛑 [GIỚI HẠN TOPCV] {limit_msg}")
        mark_topcv_daily_limited(limit_msg)
        return {"status": "DAILY_LIMIT_REACHED", "title": job_info["title"], "reason": limit_msg}

    if not job_info.get("hasApplyBtn"):
        log("⚠️ Không tìm thấy nút ứng tuyển hợp lệ (việc làm có thể đã đóng, hết hạn hoặc đã ứng tuyển trước đó).")
        await save_error(page, job_url, "NO_APPLY_BTN", "Không tìm thấy nút ứng tuyển hợp lệ hoặc đã nộp")
        return {"status": "NO_APPLY_BTN", "title": job_info["title"]}

    # 2. Bấm nút Ứng tuyển ngay để mở Modal
    log("🚀 Nhấn nút 'Ứng tuyển ngay' (chỉ bấm nút nộp lần đầu, loại trừ hoàn toàn nút nộp lại/re-apply)...")
    click_res = await page.evaluate("""() => {
        const btns = Array.from(document.querySelectorAll('a.open-apply-modal, a.btn-apply, a.btn-apply-job, .btn-action-job.btn-apply, button.btn-apply'));
        const safeBtn = btns.find(b => {
            const txt = (b.innerText || "").trim().toLowerCase();
            const hasAction = txt.includes('ứng tuyển') || txt.includes('nộp');
            const hasForbidden = txt.includes('lại') || txt.includes('đã') || txt.includes('reapply') || txt.includes('re-apply') || txt.includes('cập nhật');
            return hasAction && !hasForbidden && b.offsetWidth > 0 && b.offsetHeight > 0;
        });
        if (safeBtn) {
            safeBtn.click();
            return { clicked: true, text: safeBtn.innerText.trim() };
        }
        return { clicked: false, text: "" };
    }""")

    if not click_res.get("clicked"):
        log("⚠️ Không tìm thấy nút nộp đơn hợp lệ chưa từng ứng tuyển (có thể là nút Ứng tuyển lại). Bỏ qua!")
        return {"status": "ALREADY_APPLIED", "title": job_info["title"], "reason": "No safe apply button"}

    await asyncio.sleep(2.0)

    # 3. Chờ Modal hiển thị
    modal_opened = await page.evaluate("""() => {
        const modal = document.querySelector('#modal-apply-cv, #modal-apply');
        return modal ? (modal.offsetWidth > 0 && modal.offsetHeight > 0) : false;
    }""")

    if not modal_opened:
        log("❌ Modal ứng tuyển (#modal-apply-cv) không mở được (có thể phiên đăng nhập đã hết hạn hoặc bị chặn).")
        await save_error(page, job_url, "MODAL_NOT_OPENED", "Modal ứng tuyển không mở được sau khi click nút Ứng tuyển")
        return {"status": "MODAL_NOT_OPENED", "title": job_info["title"], "reason": "Modal ứng tuyển không mở được"}

    log("✅ Modal ứng tuyển đã mở thành công.")

    # 3.1. Kiểm tra ngay nếu Modal mở ra chứa cảnh báo giới hạn / bất thường
    early_limit = await page.evaluate("""() => {
        const modal = document.querySelector('#modal-apply-cv, #modal-apply, .modal.in, .modal.show, [role="dialog"]');
        if (!modal) return { isLimited: false, msg: "" };
        const text = (modal.innerText || "").toLowerCase();
        const limitKeywords = [
            "dấu hiệu bất thường",
            "quay lại ứng tuyển vào ngày mai",
            "giới hạn ứng tuyển",
            "đạt giới hạn",
            "vượt quá số lần",
            "vượt quá số lượt",
            "quá giới hạn"
        ];
        for (const kw of limitKeywords) {
            if (text.includes(kw)) {
                return { isLimited: true, msg: modal.innerText.trim().substring(0, 300) };
            }
        }
        return { isLimited: false, msg: "" };
    }""")

    if early_limit.get("isLimited"):
        alert_msg = early_limit.get("msg") or "Tài khoản của bạn có dấu hiệu bất thường, vui lòng quay lại ứng tuyển vào ngày mai"
        log(f"\n🛑 [PHÁT HIỆN GIỚI HẠN TOPCV KHI MỞ MODAL]: {alert_msg}")
        mark_topcv_daily_limited(alert_msg)
        clean_id_match = re.search(r"/(\d+)\.html", job_url)
        c_id = clean_id_match.group(1) if clean_id_match else "unknown"
        limit_shot = os.path.join(BASE_DIR, f"apply_limit_{c_id}.png")
        try:
            await page.screenshot(path=limit_shot)
            log(f"📸 Đã lưu ảnh minh chứng giới hạn: {limit_shot}")
        except Exception:
            pass
        return {
            "status": "DAILY_LIMIT_REACHED",
            "title": job_info["title"],
            "company": job_info["company"],
            "reason": alert_msg,
            "proof": limit_shot
        }

    # 4. Tạo thư giới thiệu phù hợp
    cover_letter = generate_tailored_cover_letter(job_info["title"], job_info["company"], job_info["description"])
    log("✍️  Thư giới thiệu sinh ra:\n" + "-"*40 + "\n" + cover_letter + "\n" + "-"*40)

    # 5. Điền form trong Modal: Chọn CV, cuộn trang, điền thư, tích đồng ý
    log("⚙️  Đang chọn CV, cuộn modal, điền thư giới thiệu và tích điều khoản...")
    fill_result = await page.evaluate(f"""(() => {{
        const modal = document.querySelector('#modal-apply-cv, #modal-apply');
        if (!modal) return {{ success: false, reason: 'No modal' }};

        // 1. Đảm bảo chọn CV gần nhất (N_P_H_H_Quantum_Operations_Dossier_VI.pdf)
        const lastCvRadio = modal.querySelector('.list-cvs_item.is-last-apply input[type=radio], input[name=cvid]');
        if (lastCvRadio && !lastCvRadio.checked) {{
            lastCvRadio.click();
        }}

        // 2. Cuộn nội dung Modal xuống phần thư giới thiệu
        const modalBody = modal.querySelector('.modal-body') || modal;
        modalBody.scrollTop = 650;

        // 3. Điền thư giới thiệu
        const letterTextarea = modal.querySelector('#letter, textarea[name=letter]');
        if (letterTextarea) {{
            letterTextarea.value = {json.dumps(cover_letter)};
            letterTextarea.dispatchEvent(new Event('input', {{ bubbles: true }}));
            letterTextarea.dispatchEvent(new Event('change', {{ bubbles: true }}));
        }}

        // 4. Tích điều khoản bảo vệ dữ liệu cá nhân (BẮT BUỘC)
        const privacyCb = modal.querySelector('#input-employer-data-protection, input[name=is-confirm-data-protection]');
        if (privacyCb && !privacyCb.checked) {{
            privacyCb.click();
        }}

        const submitBtn = modal.querySelector('#btn-apply, button[type=submit].btn-theme');

        return {{
            success: true,
            cvChecked: lastCvRadio ? lastCvRadio.checked : false,
            letterLength: letterTextarea ? letterTextarea.value.length : 0,
            privacyChecked: privacyCb ? privacyCb.checked : false,
            submitBtnReady: submitBtn ? !submitBtn.disabled : false
        }};
    }})()""")

    log(f"   Trạng thái điền form: {fill_result}")
    if not fill_result.get("success"):
        log("❌ Không thể điền form ứng tuyển vì không tìm thấy modal #modal-apply-cv.")
        await save_error(page, job_url, "MODAL_NOT_OPENED", str(fill_result))
        return {"status": "MODAL_NOT_OPENED", "title": job_info["title"], "reason": "No apply modal found"}

    await asyncio.sleep(1.5)

    # 6. Chế độ Thử nghiệm (Dry-Run) hay Nộp thật
    clean_job_id = re.search(r"/(\d+)\.html", job_url)
    job_id_str = clean_job_id.group(1) if clean_job_id else str(random.randint(1000, 9999))
    proof_path = os.path.join(BASE_DIR, f"apply_proof_{job_id_str}.png")

    if dry_run:
        log("🛡️  CHẾ ĐỘ DRY-RUN: Đã chuẩn bị sẵn sàng toàn bộ form, KHÔNG bấm Nộp thật.")
        await page.screenshot(path=proof_path)
        log(f"📸 Đã lưu ảnh chụp trạng thái sẵn sàng: {proof_path}")
        return {
            "status": "DRY_RUN_READY",
            "title": job_info["title"],
            "company": job_info["company"],
            "letter": cover_letter,
            "proof": proof_path
        }

    # 7. BẤM NỘP HỒ SƠ ỨNG TUYỂN
    log("🚀 Nhấn nút 'Nộp hồ sơ ứng tuyển'...")
    try:
        clicked = await page.evaluate("""() => {
            const modal = document.querySelector('#modal-apply-cv, #modal-apply');
            if (!modal) return false;
            const submitBtn = modal.querySelector('#btn-apply, button[type=submit].btn-theme, button[type=submit], .btn-apply-job');
            if (submitBtn) {
                submitBtn.scrollIntoView({ behavior: 'instant', block: 'center' });
                submitBtn.click();
                return true;
            }
            return false;
        }""")
        if not clicked:
            submit_loc = page.locator("#modal-apply-cv #btn-apply, #modal-apply #btn-apply, #modal-apply-cv button[type=submit]").first
            await submit_loc.scroll_into_view_if_needed()
            await submit_loc.click(force=True)
    except Exception as click_err:
        log(f"[!] Warning click submit button: {click_err}")
        try:
            await page.evaluate("""() => {
                const btn = document.querySelector('#modal-apply-cv button[type=submit], #modal-apply-cv #btn-apply');
                if (btn) btn.click();
            }""")
        except Exception:
            pass
    log("⏳ Đang chờ xác nhận từ hệ thống TopCV...")
    await asyncio.sleep(6.0)

    # Kiểm tra xác nhận thành công hoặc cảnh báo giới hạn / bất thường (CHỈ kiểm tra trên modal/toast/alert đang hiển thị, KHÔNG quét bodyText của JD)
    submit_status = {"isSuccess": False, "isLimited": False, "alertMsg": "", "modalStillOpen": False, "navigated": False}
    try:
        submit_status = await page.evaluate("""() => {
            const bodyText = document.body ? document.body.innerText : "";
            const visibleModals = Array.from(document.querySelectorAll('.modal-body, .modal.in, .modal.show, .alert, [role="dialog"], .toast-message, .swal2-popup, #modal-apply-cv, #modal-apply'))
                .filter(m => m.offsetWidth > 0 && m.offsetHeight > 0);
            const modalText = visibleModals.map(m => m.innerText || "").join(" ");
            const modalTextLower = modalText.toLowerCase();

            // Kiểm tra thông báo giới hạn / bất thường CHỈ trong modal/toast/alert đang hiển thị
            const limitKeywords = [
                "dấu hiệu bất thường",
                "quay lại ứng tuyển vào ngày mai",
                "giới hạn ứng tuyển",
                "đạt giới hạn",
                "vượt quá số lần",
                "vượt quá số lượt",
                "quá giới hạn"
            ];
            for (const kw of limitKeywords) {
                if (modalTextLower.includes(kw)) {
                    return { isSuccess: false, isLimited: true, alertMsg: modalText.trim().substring(0, 300), modalStillOpen: true, navigated: false };
                }
            }

            const isSuccess = bodyText.includes('Ứng tuyển thành công') ||
                              bodyText.includes('Hồ sơ của bạn đã được gửi') ||
                              !!document.querySelector('.modal-apply-success, #modal-apply-success');
            const applyModalOpen = Array.from(document.querySelectorAll('#modal-apply-cv, #modal-apply, .modal.show, .modal.in'))
                .some(m => m.offsetWidth > 0 && m.offsetHeight > 0 && (m.innerText || '').includes('Ứng tuyển'));
            const alertMsg = document.querySelector('.alert-danger, .toast-message, .error-message, .text-danger')?.innerText?.trim() || "";
            return { isSuccess: isSuccess, isLimited: false, alertMsg: alertMsg, modalStillOpen: applyModalOpen, navigated: false };
        }""")
    except Exception as e:
        log(f"[*] Trang đã chuyển hướng hoặc tải lại sau khi nộp (Navigation confirmed): {e}")
        submit_status = {"isSuccess": False, "isLimited": False, "alertMsg": "", "modalStillOpen": False, "navigated": True}

    # Xử lý nếu phát hiện giới hạn TopCV sau khi nộp
    if submit_status.get("isLimited"):
        raw_msg = submit_status.get("alertMsg") or "Tài khoản của bạn có dấu hiệu bất thường, vui lòng quay lại ứng tuyển vào ngày mai"
        log(f"\n🛑 [PHÁT HIỆN GIỚI HẠN TOPCV]: {raw_msg}")
        mark_topcv_daily_limited(raw_msg)
        limit_shot = os.path.join(BASE_DIR, f"apply_limit_{job_id_str}.png")
        try:
            await page.screenshot(path=limit_shot)
            log(f"📸 Đã lưu ảnh minh chứng giới hạn: {limit_shot}")
        except Exception:
            pass
        return {
            "status": "DAILY_LIMIT_REACHED",
            "title": job_info["title"],
            "company": job_info["company"],
            "reason": raw_msg,
            "proof": limit_shot
        }

    verified_success = bool(submit_status.get("isSuccess")) or (bool(submit_status.get("navigated")) and not submit_status.get("alertMsg"))
    if not verified_success:
        if submit_status.get("modalStillOpen") or submit_status.get("alertMsg"):
            log(f"❌ Không xác nhận được nộp thành công trên TopCV (modalOpen={submit_status.get('modalStillOpen')}, alert={submit_status.get('alertMsg')!r}).")
            await save_error(page, job_url, "SUBMIT_UNVERIFIED", submit_status.get("alertMsg") or "Modal vẫn mở và thiếu thông báo thành công")
            return {"status": "ERROR", "title": job_info["title"], "reason": submit_status.get("alertMsg") or "Submit unverified"}
        # Last check on reloaded job page for applied badge
        try:
            await page.reload(wait_until="domcontentloaded", timeout=25000)
            await asyncio.sleep(2.0)
            recheck_applied = await page.evaluate("() => { const t = (document.body?.innerText || '').toLowerCase(); return t.includes('đã ứng tuyển') || t.includes('ứng tuyển lại'); }")
            if recheck_applied:
                verified_success = True
        except Exception:
            pass

    if not verified_success:
        log("❌ Không xác nhận được trạng thái 'Ứng tuyển thành công' / 'Đã ứng tuyển' trên TopCV — từ chối ghi nhận thành công giả.")
        await save_error(page, job_url, "SUBMIT_UNVERIFIED", "Không thấy dấu hiệu xác nhận sau khi nộp")
        return {"status": "ERROR", "title": job_info["title"], "reason": "Submit unverified"}

    try:
        await page.screenshot(path=proof_path)
        log(f"📸 Đã lưu ảnh chụp kết quả: {proof_path}")
    except Exception as e:
        log(f"[!] Warning screenshot: {e}")

    log("🎉 KẾT QUẢ ỨNG TUYỂN: XÁC NHẬN THÀNH CÔNG")
    return {
        "status": "SUCCESS",
        "title": job_info["title"],
        "company": job_info["company"],
        "letter": cover_letter,
        "proof": proof_path
    }

async def run(target_url=None, dry_run=None, max_applies=None):
    # Kiểm tra cờ giới hạn ngày TopCV ngay từ đầu
    is_limited, limit_reason = is_topcv_daily_limited()
    if is_limited:
        log(f"\n🛑 [BỎ QUA TOPCV] TopCV đã bị giới hạn trong ngày hôm nay ({get_vn_today_str()}):")
        log(f"   Lý do: {limit_reason}")
        log(f"⏩ Tự động BỎ QUA TopCV ca này theo cấu hình để bảo vệ tài khoản và tiết kiệm thời gian.\n")
        return

    if target_url is None:
        target_url = os.environ.get("APPLY_JOB_URL", "").strip()
    if dry_run is None:
        dry_run = os.environ.get("DRY_RUN", "false").lower() == "true"
    if max_applies is None:
        max_applies = int(os.environ.get("MAX_APPLIES", "30"))

    applied_set, applied_dict = load_applied_history()
    log(f"📚 Sổ cái các việc làm đã ứng tuyển ban đầu: {len(applied_set)} việc làm.")

    async with async_playwright() as p:
        browser = await p.chromium.launch(
            headless=True,
            args=[
                "--no-sandbox",
                "--disable-setuid-sandbox",
                "--disable-blink-features=AutomationControlled",
                "--disable-dev-shm-usage"
            ]
        )
        proxy_config = None if os.environ.get("DISABLE_TOPCV_PROXY", "false").lower() == "true" or os.environ.get("DISABLE_PROXY", "false").lower() == "true" else get_proxy_config()
        if proxy_config:
            log(f"🌐 Đã cấu hình Residential/4G Proxy: {proxy_config.get('server')}")

        context_kwargs = {
            "viewport": {"width": 1440, "height": 900},
            "user_agent": "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36",
            "locale": "vi-VN",
            "timezone_id": "Asia/Ho_Chi_Minh"
        }
        if proxy_config:
            context_kwargs["proxy"] = proxy_config

        context = await browser.new_context(**context_kwargs)

        async def block_heavy_resources(route):
            try:
                req = route.request
                if any(k in req.url for k in ["google-analytics", "googletagmanager", "facebook", "doubleclick", "clarity", "hotjar", "tiktok"]):
                    await route.abort()
                else:
                    await route.continue_()
            except Exception:
                pass

        await context.route("**/*", block_heavy_resources)
        page = await context.new_page()
        try:
            stealth = Stealth()
            await stealth.apply_stealth_async(page)
            log("[*] Đã kích hoạt chế độ chống nhận diện Bot (Playwright Stealth).")
        except Exception as e:
            log(f"[!] Warning stealth: {e}")

        # 1. Nạp Cookies & Xác nhận trạng thái đăng nhập
        await inject_cookies(context)
        is_logged_in = await verify_and_ensure_login(page, context)
        if not is_logged_in:
            log("❌ Không thể xác thực tài khoản TopCV. Dừng applier để tránh lỗi giả khi chưa đăng nhập.")
            try:
                auth_fail_report = {
                    "platform": "TopCV",
                    "timestamp": datetime.now().isoformat(),
                    "todo_count": 0,
                    "applied_count": 0,
                    "applied_jobs": [],
                    "auth_failed": True,
                    "skipped_counts": {"already_applied": 0, "expired": 0, "cf_blocked": 0, "daily_limit": 0, "errors": 1},
                    "skipped_details": [{"url": page.url, "title": "Auth Failed", "reason": "Không thể xác thực tài khoản TopCV"}]
                }
                with open(os.path.join(BASE_DIR, "session_report.json"), "w", encoding="utf-8") as f:
                    json.dump(auth_fail_report, f, indent=2, ensure_ascii=False)
            except Exception:
                pass
            await browser.close()
            return

        # 2. Đồng bộ toàn bộ lịch sử các việc đã từng nộp trên TopCV vào Sổ cái
        await sync_topcv_applied_history(page, applied_set, applied_dict)

        # 3. Lọc danh sách To-Do List: CHỈ LẤY CÁC VIỆC THỰC SỰ CHƯA TỪNG ỨNG TUYỂN
        # Lấy dư buffer (max_applies * 4) để nếu gặp tin đã nộp hoặc hết hạn thì vẫn lướt tiếp cho tới khi nộp đủ max_applies đơn thực tế
        queue_limit = max(max_applies * 4, 120)
        jobs_to_apply = []
        if target_url:
            jobs_to_apply = [target_url]
        else:
            # Ưu tiên các việc làm mới vừa quét trong phiên này
            if os.path.exists(SESSION_JOBS_FILE):
                with open(SESSION_JOBS_FILE, "r", encoding="utf-8") as f:
                    for line in f:
                        u = line.strip().split('?')[0].split('#')[0]
                        if u and u not in applied_set and u not in jobs_to_apply:
                            jobs_to_apply.append(u)
                            if len(jobs_to_apply) >= queue_limit:
                                break

            # Nếu chưa đủ số lượng buffer ca này, lấy thêm từ kho lịch sử toàn bộ các việc đã quét
            if len(jobs_to_apply) < queue_limit and os.path.exists(HISTORY_TXT):
                with open(HISTORY_TXT, "r", encoding="utf-8") as f:
                    for line in f:
                        u = line.strip().split('?')[0].split('#')[0]
                        if u and u not in applied_set and u not in jobs_to_apply:
                            jobs_to_apply.append(u)
                            if len(jobs_to_apply) >= queue_limit:
                                break

        session_report = {
            "platform": "TopCV",
            "timestamp": datetime.now().isoformat(),
            "todo_count": len(jobs_to_apply),
            "applied_count": 0,
            "applied_jobs": [],
            "skipped_counts": {
                "already_applied": 0,
                "expired": 0,
                "cf_blocked": 0,
                "daily_limit": 0,
                "errors": 0
            },
            "skipped_details": []
        }

        if not jobs_to_apply:
            log("🎉 Tất cả việc làm trong kho lưu trữ đều đã được ứng tuyển hoặc chưa có việc làm mới nào cần nộp!")
            report_path = os.path.join(BASE_DIR, "session_report.json")
            try:
                with open(report_path, "w", encoding="utf-8") as f:
                    json.dump(session_report, f, indent=2, ensure_ascii=False)
            except Exception:
                pass
            await browser.close()
            return

        log(f"\n🎯 Danh sách ứng viên To-Do: {len(jobs_to_apply)} việc làm chưa nộp (Mục tiêu nộp thành công: {max_applies} đơn).")

        consecutive_blocks = 0
        for idx, job_url in enumerate(jobs_to_apply, 1):
            if session_report["applied_count"] >= max_applies:
                log(f"\n🏁 Đã nộp thành công đủ {max_applies} việc làm mục tiêu cho ca TopCV. Kết thúc phiên!")
                break

            log(f"\n==================================================")
            log(f"📌 [{idx}/{len(jobs_to_apply)} | Đã nộp: {session_report['applied_count']}/{max_applies}] TIẾN TRÌNH: {job_url}")
            try:
                res = await apply_to_single_job(page, job_url, dry_run=dry_run)
                st = res.get("status")
                if st in ["SUCCESS", "SUBMITTED"]:
                    consecutive_blocks = 0
                    session_report["applied_count"] += 1
                    session_report["applied_jobs"].append({
                        "title": res.get("title", ""),
                        "company": res.get("company", ""),
                        "url": job_url,
                        "status": st,
                        "proof": res.get("proof", "")
                    })
                    save_applied_record(applied_dict, job_url, res.get("title", ""), res.get("company", ""), res.get("letter", ""), res.get("proof", ""))
                elif st == "ALREADY_APPLIED":
                    consecutive_blocks = 0
                    session_report["skipped_counts"]["already_applied"] += 1
                    session_report["skipped_details"].append({"url": job_url, "title": res.get("title", ""), "reason": "Đã ứng tuyển trước đó"})
                    save_applied_record(applied_dict, job_url, res.get("title", ""), "", "Đã ứng tuyển trước đó trên TopCV", "")
                elif st in ["EXPIRED", "NO_APPLY_BTN"]:
                    consecutive_blocks = 0
                    session_report["skipped_counts"]["expired"] += 1
                    session_report["skipped_details"].append({"url": job_url, "title": res.get("title", ""), "reason": "Tin tuyển dụng hết hạn hoặc đã đóng"})
                    save_applied_record(applied_dict, job_url, res.get("title", "Tin hết hạn"), "", "Tin tuyển dụng hết hạn trên TopCV", "")
                elif st == "CF_BLOCKED":
                    session_report["skipped_counts"]["cf_blocked"] += 1
                    session_report["skipped_details"].append({"url": job_url, "title": res.get("title", ""), "reason": "Bị Cloudflare WAF chặn"})
                    consecutive_blocks += 1
                    if consecutive_blocks >= 3:
                        log(f"\n🛑 [CIRCUIT BREAKER] Gặp 3 lỗi Cloudflare WAF liên tiếp. Tạm dừng ca TopCV để bảo vệ tài khoản.\n")
                        break
                elif st == "DAILY_LIMIT_REACHED":
                    session_report["skipped_counts"]["daily_limit"] += 1
                    session_report["skipped_details"].append({"url": job_url, "title": res.get("title", ""), "reason": "Chạm giới hạn tài khoản trong ngày"})
                    log(f"\n🛑 [DỪNG TIẾN TRÌNH TOPCV] Chạm giới hạn tài khoản hôm nay: {res.get('reason')}")
                    log("⏩ Đã khoá cờ giới hạn ngày hôm nay. Các ca tiếp theo trong ngày sẽ tự động bỏ qua TopCV.\n")
                    break
                elif st in ["PAGE_LOAD_ERROR", "ERROR", "MODAL_NOT_OPENED"]:
                    session_report["skipped_counts"]["errors"] += 1
                    session_report["skipped_details"].append({"url": job_url, "title": res.get("title", ""), "reason": str(res.get("reason", "Lỗi nộp đơn"))})
                    consecutive_blocks += 1
                    if consecutive_blocks >= 3:
                        log(f"\n🛑 [CIRCUIT BREAKER] Gặp 3 lỗi mạng liên tiếp ({st}). Tạm dừng ca TopCV.\n")
                        break
            except Exception as e:
                log(f"❌ Lỗi khi xử lý job {job_url}: {e}. Tự động bỏ qua và chuyển sang job tiếp theo.")
                await save_error(page, job_url, "UNEXPECTED_LOOP_EXCEPTION", str(e))
                session_report["skipped_counts"]["errors"] += 1
                session_report["skipped_details"].append({"url": job_url, "title": "", "reason": str(e)})
                consecutive_blocks += 1
                if consecutive_blocks >= 3:
                    log("\n🛑 [CIRCUIT BREAKER] Gặp 3 ngoại lệ liên tiếp. Tạm dừng ca TopCV.\n")
                    break
            await asyncio.sleep(random.uniform(4.0, 7.0))

        # Lưu session_report.json
        try:
            report_path = os.path.join(BASE_DIR, "session_report.json")
            with open(report_path, "w", encoding="utf-8") as f:
                json.dump(session_report, f, indent=2, ensure_ascii=False)
            log(f"💾 Đã lưu báo cáo phiên TopCV: {report_path}")
        except Exception as e:
            log(f"⚠️ Lỗi lưu session_report.json: {e}")

        await browser.close()

if __name__ == "__main__":
    import argparse
    parser = argparse.ArgumentParser(description="TopCV Automated Applier")
    parser.add_argument("--max", type=int, default=int(os.environ.get("MAX_APPLIES", "30")), help="Số lượng việc làm tối đa nộp")
    parser.add_argument("--dry-run", action="store_true", default=os.environ.get("DRY_RUN", "false").lower() == "true", help="Chế độ thử nghiệm không nộp thật")
    parser.add_argument("--target-url", type=str, default=os.environ.get("APPLY_JOB_URL", "").strip(), help="URL việc làm cụ thể muốn nộp")
    args = parser.parse_args()

    asyncio.run(run(target_url=args.target_url, dry_run=args.dry_run, max_applies=args.max))

