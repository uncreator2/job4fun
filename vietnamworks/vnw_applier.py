import os
import sys
import json
import time
import re
from datetime import datetime
from playwright.sync_api import sync_playwright

try:
    from playwright_stealth import Stealth
except ImportError:
    Stealth = None

# Path configuration
SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
PARENT_DIR = os.path.dirname(SCRIPT_DIR)
TOPCV_DIR = os.path.join(PARENT_DIR, "topcv")
SHARED_DIR = os.path.join(PARENT_DIR, "shared")

for p in [SCRIPT_DIR, TOPCV_DIR, SHARED_DIR]:
    if os.path.exists(p) and p not in sys.path:
        sys.path.append(p)

try:
    from proxy_utils import get_proxy_config
except ImportError:
    def get_proxy_config():
        proxy_str = os.environ.get("PROXY_SERVER", "").strip()
        if not proxy_str:
            return None
        m = re.match(r"^([a-zA-Z0-9.\-]+):(\d+):([^:@]+):([^:@]+)$", proxy_str)
        if m:
            host, port, user, pwd = m.groups()
            return {"server": f"http://{host}:{port}", "username": user, "password": pwd}
        return {"server": proxy_str}

EXTRACTED_HISTORY_FILE = os.path.join(SCRIPT_DIR, "extracted_jobs_history.json")
APPLIED_HISTORY_FILE = os.path.join(SCRIPT_DIR, "applied_jobs_history.json")
APPLIED_HISTORY_TXT = os.path.join(SCRIPT_DIR, "applied_jobs_history.txt")
ERRORS_DIR = os.path.join(SCRIPT_DIR, "errors")
os.makedirs(ERRORS_DIR, exist_ok=True)

MAX_APPLIES_DEFAULT = 100
DRY_RUN_DEFAULT = False

def safe_goto(page, url, wait_until="domcontentloaded", timeout=40000, max_retries=3):
    last_err = None
    for attempt in range(1, max_retries + 1):
        try:
            return page.goto(url, wait_until=wait_until, timeout=timeout)
        except Exception as e:
            last_err = e
            err_str = str(e)
            if any(k in err_str for k in ["ERR_CONNECTION_RESET", "ERR_TIMED_OUT", "ERR_NETWORK_CHANGED", "Timeout", "net::"]):
                print(f"⚠️ Gián đoạn mạng ({attempt}/{max_retries}) khi tải {url}: {e}")
                time.sleep(2 * attempt)
            else:
                raise e
    raise last_err

def load_cookies():
    env_cookies = os.environ.get("VNW_COOKIES", "") or os.environ.get("COOKIES", "")
    if env_cookies:
        try:
            return json.loads(env_cookies)
        except Exception:
            pass

    for fname in os.listdir(SCRIPT_DIR):
        if fname.endswith(".json") and "vietnamworks" in fname.lower():
            try:
                with open(os.path.join(SCRIPT_DIR, fname), "r", encoding="utf-8") as f:
                    return json.load(f)
            except Exception:
                pass
    return []

def format_cookies_for_playwright(raw_cookies):
    cookies = []
    for c in raw_cookies:
        cookie = {
            "name": c["name"],
            "value": c["value"],
            "domain": c.get("domain", ".vietnamworks.com"),
            "path": c.get("path", "/"),
        }
        if "secure" in c:
            cookie["secure"] = c["secure"]
        if "httpOnly" in c:
            cookie["httpOnly"] = c["httpOnly"]
        cookies.append(cookie)
    return cookies

def load_applied_history():
    applied = {}
    if os.path.exists(APPLIED_HISTORY_FILE):
        try:
            with open(APPLIED_HISTORY_FILE, "r", encoding="utf-8") as f:
                data = json.load(f)
                if isinstance(data, list):
                    for item in data:
                        url = item.get("url")
                        if url:
                            applied[url] = item
                elif isinstance(data, dict):
                    applied = data
        except Exception as e:
            print(f"⚠️ Lỗi đọc applied history JSON: {e}")

    # Fallback to TXT ledger
    if os.path.exists(APPLIED_HISTORY_TXT):
        try:
            with open(APPLIED_HISTORY_TXT, "r", encoding="utf-8") as f:
                for line in f:
                    url = line.strip()
                    if url and url not in applied:
                        applied[url] = {"url": url, "applied_at": "unknown"}
        except Exception as e:
            print(f"⚠️ Lỗi đọc applied history TXT: {e}")
    return applied

def save_applied_history(applied_dict):
    try:
        with open(APPLIED_HISTORY_FILE, "w", encoding="utf-8") as f:
            json.dump(list(applied_dict.values()), f, ensure_ascii=False, indent=2)
        with open(APPLIED_HISTORY_TXT, "w", encoding="utf-8") as f:
            for url in applied_dict.keys():
                f.write(f"{url}\n")
    except Exception as e:
        print(f"⚠️ Lỗi lưu applied history: {e}")

def handle_experience_modal(page):
    try:
        modal_btn = page.locator('button:has-text("Tiếp tục với Vietnamworks")')
        if modal_btn.count() > 0 and modal_btn.first.is_visible():
            modal_btn.first.click()
            page.wait_for_timeout(1000)
            return True
    except Exception:
        pass
    return False

def verify_and_ensure_login(page):
    print("🔍 Đang kiểm tra trạng thái đăng nhập VietnamWorks...")
    try:
        safe_goto(page, "https://www.vietnamworks.com/", wait_until="domcontentloaded", timeout=35000)
        page.wait_for_timeout(2000)
        handle_experience_modal(page)

        profile_btn = page.locator('button[aria-label="profile-button"]')
        if profile_btn.count() > 0 and profile_btn.first.is_visible():
            print("✅ Đã xác thực đăng nhập thành công vào tài khoản VietnamWorks.")
            return True
    except Exception as e:
        print(f"⚠️ Kiểm tra đăng nhập gặp lỗi: {e}")

    # Fallback login attempt (supports VNW_ENV secret and local env.txt)
    raw_vnw_env = os.environ.get("VNW_ENV", "").strip()
    lines = [l.strip() for l in raw_vnw_env.splitlines() if l.strip()] if raw_vnw_env else []
    env_file = os.path.join(SCRIPT_DIR, "env.txt")
    if len(lines) < 2 and os.path.exists(env_file):
        try:
            with open(env_file, "r", encoding="utf-8") as f:
                lines = [l.strip() for l in f if l.strip()]
        except Exception:
            pass
    if len(lines) >= 2:
        try:
            user, pwd = lines[0], lines[1]
            print("🔐 Thử đăng nhập tự động bằng tài khoản VNW...")
            safe_goto(page, "https://www.vietnamworks.com/login", wait_until="domcontentloaded", timeout=35000)
            page.wait_for_timeout(2000)
            handle_experience_modal(page)

            email_input = page.locator('input[type="email"], input[name="username"], input[name="email"], input#email, input[placeholder*="email"]')
            if email_input.count() > 0:
                email_input.first.fill(user)
                pwd_input = page.locator('input[type="password"], input[name="password"]')
                pwd_input.first.fill(pwd)
                submit_login = page.locator('button[type="submit"], button:has-text("Đăng nhập")')
                submit_login.first.click()
                page.wait_for_timeout(5000)
                handle_experience_modal(page)
                return True
        except Exception as e:
            print(f"❌ Thử đăng nhập tự động thất bại: {e}")
    return False

def sync_vnw_applied_history(page, applied_dict):
    """
    Scrapes https://www.vietnamworks.com/quan-ly-nghe-nghiep/viec-lam-cua-toi
    to synchronize already-applied jobs into our ledger.
    """
    print("🔄 Đang đồng bộ lịch sử ứng tuyển từ VietnamWorks...")
    try:
        history_url = "https://www.vietnamworks.com/quan-ly-nghe-nghiep/viec-lam-cua-toi"
        safe_goto(page, history_url, wait_until="domcontentloaded", timeout=35000)
        page.wait_for_timeout(3000)
        handle_experience_modal(page)

        applied_links = page.evaluate("""() => {
            const links = Array.from(document.querySelectorAll('a[href*="-jv"]')).map(a => a.href.split('?')[0]);
            return Array.from(new Set(links));
        }""")

        synced_count = 0
        for url in applied_links:
            if url not in applied_dict:
                applied_dict[url] = {
                    "url": url,
                    "status": "ALREADY_APPLIED_PORTAL",
                    "synced_at": datetime.now().isoformat()
                }
                synced_count += 1

        print(f"✅ Đã đồng bộ {len(applied_links)} việc làm từ cổng VietnamWorks (+{synced_count} mới).")
        save_applied_history(applied_dict)
    except Exception as e:
        print(f"⚠️ Đồng bộ lịch sử tuyển dụng gặp lỗi: {e}")

def check_daily_limit(page):
    """
    Kiểm tra xem VietnamWorks có thông báo đạt giới hạn nộp hồ sơ / số lượt nộp trong ngày hay không.
    Trả về (True, message) nếu đạt giới hạn, ngược lại (False, None).
    """
    keywords = [
        "đạt giới hạn", "hết lượt", "vượt quá số lần", "vượt quá số lượt",
        "giới hạn nộp", "giới hạn ứng tuyển", "ứng tuyển trong ngày",
        "tối đa trong ngày", "lượt nộp đơn trong ngày",
        "application limit", "daily limit", "reached limit", "limit exceeded"
    ]
    try:
        # 1. Kiểm tra toast / notification / alert
        elements = page.locator('[role="alert"], [class*="toast"], [class*="Toast"], [class*="notification"], .ant-message, .ant-notification, .alert')
        count = elements.count()
        for i in range(count):
            try:
                el = elements.nth(i)
                if el.is_visible():
                    text = el.inner_text().strip()
                    text_lower = text.lower()
                    for kw in keywords:
                        if kw in text_lower:
                            return True, text
            except Exception:
                continue

        # 2. Kiểm tra modal hoặc dialog cảnh báo giới hạn
        dialogs = page.locator('[role="dialog"], .modal, [class*="Modal"]')
        if dialogs.count() > 0:
            for i in range(dialogs.count()):
                try:
                    d = dialogs.nth(i)
                    if d.is_visible():
                        text = d.inner_text().strip()
                        text_lower = text.lower()
                        for kw in keywords:
                            if kw in text_lower:
                                return True, text
                except Exception:
                    continue

        # 3. Kiểm tra thông báo đỏ / error / warning text trên trang
        err_elements = page.locator('[class*="error"], [class*="danger"], [class*="warning"]')
        for i in range(min(err_elements.count(), 10)):
            try:
                e = err_elements.nth(i)
                if e.is_visible():
                    t = e.inner_text().strip()
                    for kw in keywords:
                        if kw in t.lower():
                            return True, t
            except Exception:
                continue

    except Exception:
        pass

    return False, None

def apply_job(page, job, dry_run=False):
    url = job.get("url")
    title = job.get("title", "")
    job_id = job.get("id") or str(int(time.time()))

    print(f"\n🎯 BẮT ĐẦU XỬ LÝ VIETNAMWORKS: {title}")
    print(f"   URL: {url}")

    try:
        resp = safe_goto(page, url, wait_until="domcontentloaded", timeout=35000)
        page.wait_for_timeout(2500)
        handle_experience_modal(page)

        current_url = page.url
        if "viec-lam" not in current_url and "-jv" not in current_url:
            print(f"⚠️ Việc làm đã bị chuyển hướng hoặc đóng: {current_url}")
            return {"status": "EXPIRED", "submitted": False, "reason": "Redirected"}

        # Wait up to 10s for React SPA hydration of apply button or already-applied state
        try:
            page.wait_for_selector(
                'button:has-text("Nộp đơn"), button:has-text("Ứng tuyển"), button.apply-btn, [aria-label*="Nộp đơn"], [aria-label*="Ứng tuyển"], button:has-text("Đã nộp đơn"), button:has-text("Đã ứng tuyển")',
                timeout=10000,
                state="attached"
            )
        except Exception:
            pass

        # 1. Check if already applied or Re-apply badge/button exists
        reapply_badge = page.locator(
            'button:has-text("Ứng tuyển lại"), button:has-text("Nộp đơn lại"), button:has-text("Nộp lại"), '
            'a:has-text("Ứng tuyển lại"), a:has-text("Nộp đơn lại"), a:has-text("Nộp lại"), '
            'button:has-text("Đã nộp đơn"), button:has-text("Đã ứng tuyển"), button:has-text("Đã gửi hồ sơ"), '
            ':text-matches("Đã ứng tuyển|Đã nộp đơn|Ứng tuyển lại|Nộp đơn lại|Nộp lại hồ sơ|Re-apply|Reapply")'
        )
        if reapply_badge.count() > 0 and any(reapply_badge.nth(i).is_visible() for i in range(reapply_badge.count())):
            matched_txt = ""
            for i in range(reapply_badge.count()):
                if reapply_badge.nth(i).is_visible():
                    matched_txt = reapply_badge.nth(i).inner_text().strip()
                    break
            print(f"ℹ️ [BỎ QUA KHÔNG NỘP LẠI] Việc làm này ĐÃ TỪNG ỨNG TUYỂN trên VietnamWorks (Phát hiện: '{matched_txt}').")
            print("🛡️  Tuyệt đối KHÔNG bấm nộp lại (Re-apply) để tránh bị sàn đánh dấu spam.")
            return {"status": "ALREADY_APPLIED", "submitted": True, "reason": matched_txt}

        # 2. Look for Apply Button (MUST strictly exclude "lại", "đã", "re-apply")
        apply_btn = page.locator(
            'button:has-text("Nộp đơn"), button:has-text("Ứng tuyển"), button:has-text("Nộp hồ sơ"), '
            'a:has-text("Nộp đơn"), a:has-text("Ứng tuyển"), button.apply-btn, [aria-label*="Nộp đơn"], [aria-label*="Ứng tuyển"]'
        )
        
        target_btn = None
        for i in range(apply_btn.count()):
            candidate = apply_btn.nth(i)
            if candidate.is_visible():
                c_text = candidate.inner_text().strip().lower()
                if any(k in c_text for k in ["lại", "đã", "reapply", "re-apply", "cập nhật"]):
                    print(f"ℹ️ [BỎ QUA KHÔNG NỘP LẠI] Nút hành động là '{candidate.inner_text().strip()}' (Re-apply). Bỏ qua ngay!")
                    return {"status": "ALREADY_APPLIED", "submitted": True, "reason": candidate.inner_text().strip()}
                target_btn = candidate
                break

        # Fallback scroll to trigger lazy hydration if button isn't visible yet
        if target_btn is None:
            try:
                page.evaluate("window.scrollBy(0, 300); window.scrollBy(0, -300);")
                page.wait_for_timeout(2000)
            except Exception:
                pass
            for i in range(apply_btn.count()):
                candidate = apply_btn.nth(i)
                if candidate.is_visible():
                    c_text = candidate.inner_text().strip().lower()
                    if any(k in c_text for k in ["lại", "đã", "reapply", "re-apply", "cập nhật"]):
                        print(f"ℹ️ [BỎ QUA KHÔNG NỘP LẠI] Nút hành động là '{candidate.inner_text().strip()}' (Re-apply). Bỏ qua ngay!")
                        return {"status": "ALREADY_APPLIED", "submitted": True, "reason": candidate.inner_text().strip()}
                    target_btn = candidate
                    break

        if target_btn is None:
            print("⚠️ Không tìm thấy nút 'Nộp đơn' (có thể việc làm đã hết hạn hoặc đóng).")
            err_shot = os.path.join(ERRORS_DIR, f"error_no_btn_{job_id}.png")
            try:
                page.screenshot(path=err_shot)
            except Exception:
                pass
            return {"status": "NO_BUTTON", "submitted": False, "screenshot": err_shot}

        # Check if button is disabled by employer (applications closed)
        if target_btn.is_disabled():
            print("ℹ️ Nút 'Nộp đơn' bị vô hiệu hóa (Nhà tuyển dụng đã dừng nhận hồ sơ hoặc việc làm đã đóng).")
            return {"status": "APPLICATION_CLOSED", "submitted": False, "reason": "Apply button disabled by employer"}

        print("🚀 Nhấn nút 'Nộp đơn'...")
        modal_triggered = False
        for click_attempt in range(2):
            target_btn.click(timeout=8000)
            try:
                page.wait_for_selector(
                    'button:has-text("Tiếp tục ứng tuyển"), .vnw-popup-content, [role="dialog"] button:has-text("Ứng tuyển"), button.apply-in-form-btn',
                    timeout=6000
                )
                modal_triggered = True
                break
            except Exception:
                if click_attempt == 0:
                    print("⏳ Modal chưa bật sau lần bấm đầu (React hydration chậm), thử bấm 'Nộp đơn' lại...")
                    page.wait_for_timeout(1500)
        page.wait_for_timeout(800)

        # Check if daily limit was triggered right after clicking apply
        is_limit, limit_msg = check_daily_limit(page)
        if is_limit:
            print(f"🛑 PHÁT HIỆN ĐẠT GIỚI HẠN NỘP HỒ SƠ TRONG NGÀY: {limit_msg}")
            limit_shot = os.path.join(ERRORS_DIR, f"daily_limit_{job_id}.png")
            try:
                page.screenshot(path=limit_shot)
            except Exception:
                pass
            return {"status": "DAILY_LIMIT_REACHED", "submitted": False, "reason": limit_msg, "proof": limit_shot}

        # Check AI Upsell Modal: "Bạn có muốn tối ưu lợi thế cạnh tranh trước khi ứng tuyển?"
        ai_btn = page.locator('button:has-text("Tiếp tục ứng tuyển")')
        if ai_btn.count() > 0 and ai_btn.first.is_visible():
            print("✨ Vượt qua Popup AI: Nhấn 'Tiếp tục ứng tuyển'...")
            ai_btn.first.click(timeout=5000)
            try:
                page.wait_for_selector(
                    '.vnw-popup-content, [role="dialog"]:has-text("Ứng tuyển công việc"), button.apply-in-form-btn',
                    timeout=10000
                )
            except Exception:
                pass
            page.wait_for_timeout(1000)

        # Locate the application modal container accurately (VNW uses .vnw-popup-content without role="dialog")
        modal_root = page.locator('.vnw-popup-content, [role="dialog"], .modal').filter(has_text="Ứng tuyển công việc").first
        if modal_root.count() == 0 or not modal_root.is_visible():
            popup_fallback = page.locator('.vnw-popup-content').filter(has_text="Hồ sơ của bạn").first
            if popup_fallback.count() > 0 and popup_fallback.is_visible():
                modal_root = popup_fallback

        if modal_root.count() == 0 or not modal_root.is_visible():
            print("⚠️ Không tìm thấy hộp thoại 'Ứng tuyển công việc' (.vnw-popup-content).")
            err_shot = os.path.join(ERRORS_DIR, f"error_no_modal_{job_id}.png")
            page.screenshot(path=err_shot)
            return {"status": "MODAL_ERROR", "submitted": False, "screenshot": err_shot}

        # Wait briefly for skeleton loaders inside the modal (profile radios / privacy checkbox) to finish hydrating
        try:
            modal_root.locator('[data-check-state], input[type="radio"], input[type="checkbox"]').first.wait_for(state="visible", timeout=5000)
        except Exception:
            page.wait_for_timeout(1500)

        # Handle employer privacy checkbox strictly INSIDE modal_root
        # VNW renders a custom <div data-check-state="none"><div tabindex="0"></div><label>Tôi đồng ý...</label></div>
        privacy_ok = True
        try:
            custom_priv = modal_root.locator('[data-check-state]').filter(has_text="Tôi đồng ý")
            if custom_priv.count() == 0:
                custom_priv = modal_root.locator('[data-check-state]').filter(has_text="Quy định bảo mật")

            if custom_priv.count() > 0:
                chk_wrap = custom_priv.first
                state = (chk_wrap.get_attribute("data-check-state") or "").lower()
                if state != "checked":
                    chk_wrap.scroll_into_view_if_needed()
                    inner_box = chk_wrap.locator('div[tabindex], input[type="checkbox"], svg').first
                    if inner_box.count() > 0:
                        inner_box.click(timeout=5000)
                    else:
                        chk_wrap.click(position={"x": 8, "y": 10}, timeout=5000)
                    page.wait_for_timeout(500)
                    state = (chk_wrap.get_attribute("data-check-state") or "").lower()
                    if state != "checked" and inner_box.count() > 0:
                        inner_box.click(force=True)
                        page.wait_for_timeout(500)
                        state = (chk_wrap.get_attribute("data-check-state") or "").lower()
                if state != "checked":
                    privacy_ok = False
                else:
                    print("☑️ Đã tick 'Tôi đồng ý với Quy định bảo mật' (data-check-state=checked).")
            else:
                std_chk = modal_root.locator('input[type="checkbox"]').filter(has=page.locator('xpath=..[contains(., "Tôi đồng ý") or contains(., "Quy định bảo mật")]'))
                if std_chk.count() == 0:
                    std_row = modal_root.locator('label:has-text("Tôi đồng ý"), div:has-text("Tôi đồng ý")').locator('input[type="checkbox"]')
                    std_chk = std_row
                if std_chk.count() > 0:
                    c_el = std_chk.first
                    if not c_el.is_checked():
                        c_el.check(force=True)
                        page.wait_for_timeout(400)
                    if not c_el.is_checked():
                        privacy_ok = False
        except Exception as e_chk:
            print(f"⚠️ Lỗi khi kiểm tra/tick checkbox bảo mật: {e_chk}")

        if not privacy_ok:
            print("❌ Không thể tick checkbox 'Tôi đồng ý với Quy định bảo mật' — dừng để tránh lỗi nộp ảo.")
            err_shot = os.path.join(ERRORS_DIR, f"error_privacy_{job_id}.png")
            page.screenshot(path=err_shot)
            return {"status": "PRIVACY_UNCHECKED_ERROR", "submitted": False, "screenshot": err_shot}

        # Fill cover letter textarea if present & empty (required by some employers like Original Spin)
        try:
            cover_ta = modal_root.locator('textarea').first
            if cover_ta.count() > 0 and cover_ta.is_visible() and not cover_ta.input_value().strip():
                cover_ta.fill(
                    f"Dear Hiring Team, with over 10 years of senior leadership in B2B/B2C business development, "
                    f"commercial strategy, and regional market expansion, I am excited to contribute to your team in the {title} role."
                )
                print("✍️ Đã điền 'Thư giới thiệu' trong modal ứng tuyển.")
                page.wait_for_timeout(400)
        except Exception:
            pass

        proof_path = os.path.join(SCRIPT_DIR, f"apply_proof_vnw_{job_id}.png")

        if dry_run:
            print("🧪 [DRY-RUN] Chụp ảnh xác thực form sẵn sàng (Không bấm nộp thật)...")
            page.screenshot(path=proof_path)
            close_btn = modal_root.locator('button[aria-label="Close"], button.close, [class*="close"], button:has-text("✕")').first
            if close_btn.count() > 0 and close_btn.is_visible():
                close_btn.click()
            return {"status": "DRY_RUN_READY", "submitted": False, "proof": proof_path}

        # Real Application Submit strictly scoped to modal_root
        submit_btn = modal_root.locator('button.apply-in-form-btn, button.btn-primary:has-text("Ứng tuyển"), button:has-text("Ứng tuyển")').last
        if submit_btn.count() == 0 or not submit_btn.is_visible():
            submit_btn = page.locator('.vnw-popup-content button.apply-in-form-btn, [role="dialog"] button:has-text("Ứng tuyển"), .modal button:has-text("Ứng tuyển")').last

        if submit_btn.count() > 0 and submit_btn.is_visible():
            if submit_btn.is_disabled():
                print("❌ Nút 'Ứng tuyển' trong modal đang bị vô hiệu hóa (disabled) — thiếu trường bắt buộc hoặc chưa tick bảo mật.")
                err_shot = os.path.join(ERRORS_DIR, f"error_btn_disabled_{job_id}.png")
                page.screenshot(path=err_shot)
                return {"status": "PRIVACY_UNCHECKED_ERROR", "submitted": False, "screenshot": err_shot}

            api_confirmed = [False]
            def _on_vnw_resp(resp):
                try:
                    if resp.request.method == "POST" and ("vietnamworks.com" in resp.url) and any(k in resp.url.lower() for k in ["apply", "application"]):
                        if resp.status in (200, 201):
                            api_confirmed[0] = True
                except Exception:
                    pass

            page.on("response", _on_vnw_resp)
            print("📤 Bấm nút 'Ứng tuyển' (Nộp đơn thật)...")
            try:
                submit_btn.scroll_into_view_if_needed()
                submit_btn.click(timeout=8000)

                # Poll up to 8s for objective submission confirmation
                confirmed = False
                for _ in range(16):
                    page.wait_for_timeout(500)
                    is_limit, limit_msg = check_daily_limit(page)
                    if is_limit:
                        print(f"🛑 PHÁT HIỆN ĐẠT GIỚI HẠN NỘP HỒ SƠ TRONG NGÀY (SAU KHI BẤM NỘP): {limit_msg}")
                        limit_shot = os.path.join(ERRORS_DIR, f"daily_limit_{job_id}.png")
                        try:
                            page.screenshot(path=limit_shot)
                        except Exception:
                            pass
                        return {"status": "DAILY_LIMIT_REACHED", "submitted": False, "reason": limit_msg, "proof": limit_shot}

                    modal_closed = modal_root.count() == 0 or not modal_root.first.is_visible()
                    success_toast = page.locator(':text-matches("ứng tuyển thành công|nộp đơn thành công|gửi hồ sơ thành công", "i")').count() > 0
                    if api_confirmed[0] or success_toast or modal_closed:
                        confirmed = True
                        break
            finally:
                try:
                    page.remove_listener("response", _on_vnw_resp)
                except Exception:
                    pass

            if not confirmed:
                # Re-check page button as last resort in case modal lingered over success banner
                page.wait_for_timeout(1500)
                if page.locator('button:has-text("Đã ứng tuyển"), button:has-text("Đã nộp đơn"), :text-matches("ứng tuyển thành công|nộp đơn thành công", "i")').count() > 0:
                    confirmed = True

            if not confirmed:
                print("❌ KHÔNG xác nhận được nộp thành công trên VietnamWorks (modal vẫn mở và không thấy API 200/toast thành công).")
                err_shot = os.path.join(ERRORS_DIR, f"err_unverified_{job_id}.png")
                page.screenshot(path=err_shot)
                return {"status": "SUBMIT_UNVERIFIED", "submitted": False, "screenshot": err_shot}

            try:
                page.wait_for_load_state("domcontentloaded", timeout=5000)
                page.wait_for_timeout(1200)
            except Exception:
                pass
            page.screenshot(path=proof_path)
            print(f"📸 Đã xác nhận & lưu ảnh kết quả nộp: {proof_path}")
            return {"status": "SUBMITTED", "submitted": True, "proof": proof_path}
        else:
            print("⚠️ Không tìm thấy nút xác nhận nộp trong modal.")
            err_shot = os.path.join(ERRORS_DIR, f"error_no_submit_{job_id}.png")
            page.screenshot(path=err_shot)
            return {"status": "MODAL_ERROR", "submitted": False, "screenshot": err_shot}

    except Exception as e:
        print(f"❌ Lỗi khi xử lý việc làm {title}: {e}")
        err_shot = os.path.join(ERRORS_DIR, f"error_exception_{job_id}.png")
        try:
            page.screenshot(path=err_shot)
        except Exception:
            pass
        return {"status": "ERROR", "submitted": False, "error": str(e)}

def run_applier(max_applies=MAX_APPLIES_DEFAULT, dry_run=DRY_RUN_DEFAULT):
    print(f"\n================ BẮT ĐẦU VNW APPLIER: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')} ================")
    print(f"⚙️ Cấu hình: MAX_APPLIES = {max_applies} | DRY_RUN = {dry_run}")

    # Load extracted jobs
    if not os.path.exists(EXTRACTED_HISTORY_FILE):
        print("❌ Chưa có file extracted_jobs_history.json. Vui lòng chạy vnw_crawler.py trước.")
        return 0

    with open(EXTRACTED_HISTORY_FILE, "r", encoding="utf-8") as f:
        extracted_jobs = json.load(f)

    applied_dict = load_applied_history()
    print(f"📦 Tổng việc đã quét: {len(extracted_jobs)} | Đã nộp trong lịch sử: {len(applied_dict)}")

    # Filter unapplied jobs - sort newest first to prioritize fresh active vacancies
    unapplied_jobs = [j for j in extracted_jobs if j.get("url") not in applied_dict]
    unapplied_jobs.sort(key=lambda j: j.get("first_seen") or "", reverse=True)
    print(f"🎯 Số việc làm CHƯA NỘP còn lại: {len(unapplied_jobs)} (Đã sắp xếp ưu tiên tin tuyển dụng mới nhất)")

    if not unapplied_jobs:
        print("🎉 Bạn đã nộp toàn bộ việc làm hiện có trên VietnamWorks! Không có việc mới.")
        return 0

    # Mặc định sử dụng Residential/Mobile Proxy để tránh bị chặn IP
    proxy_cfg = None if os.environ.get("DISABLE_VNW_PROXY", "false").lower() == "true" or os.environ.get("DISABLE_PROXY", "false").lower() == "true" else get_proxy_config()
    if proxy_cfg:
        print(f"🌐 VietnamWorks sử dụng Proxy: {proxy_cfg.get('server')}")
    raw_cookies = load_cookies()
    formatted_cookies = format_cookies_for_playwright(raw_cookies)

    jobs_to_process = unapplied_jobs[:max(max_applies * 3, 90)]
    applied_count = 0
    consecutive_fails = 0

    with sync_playwright() as p:
        browser = p.chromium.launch(
            headless=True,
            proxy=proxy_cfg
        )
        context = browser.new_context(
            viewport={"width": 1366, "height": 768},
            user_agent="Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36",
            extra_http_headers={"referer": "https://www.vietnamworks.com/"}
        )
        if proxy_cfg:
            def block_heavy_resources(route):
                try:
                    req = route.request
                    if req.resource_type in ["image", "media", "font"]:
                        route.abort()
                    elif any(k in req.url for k in ["google-analytics", "googletagmanager", "facebook", "doubleclick", "clarity", "hotjar", "tiktok"]):
                        route.abort()
                    else:
                        route.continue_()
                except Exception:
                    pass
            context.route("**/*", block_heavy_resources)

        if formatted_cookies:
            context.add_cookies(formatted_cookies)

        page = context.new_page()
        if Stealth:
            try:
                Stealth().apply_stealth_sync(page)
            except Exception:
                pass

        # Check Login & Sync Portal History
        verify_and_ensure_login(page)
        sync_vnw_applied_history(page, applied_dict)

        # Re-filter in case sync found some applied
        jobs_to_process = [j for j in jobs_to_process if j.get("url") not in applied_dict]
        print(f"📋 Danh sách nộp sau khi đồng bộ: {len(jobs_to_process)} việc làm.")

        session_report = {
            "platform": "VietnamWorks",
            "timestamp": datetime.now().isoformat(),
            "todo_count": len(jobs_to_process),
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

        for idx, job in enumerate(jobs_to_process, 1):
            if applied_count >= max_applies:
                print(f"🏁 Đạt hạn mức {max_applies} việc làm cho ca VietnamWorks. Kết thúc phiên.")
                break

            print(f"\n[{idx}/{len(jobs_to_process)}] ----------------------------------------")
            res = apply_job(page, job, dry_run=dry_run)

            url = job.get("url")
            status = res.get("status")

            if status in ["SUBMITTED", "DRY_RUN_READY"]:
                consecutive_fails = 0
                applied_count += 1
                session_report["applied_count"] += 1
                session_report["applied_jobs"].append({
                    "title": job.get("title", ""),
                    "company": job.get("company", ""),
                    "url": url,
                    "status": status,
                    "proof": res.get("proof", "")
                })
                if not dry_run:
                    applied_dict[url] = {
                        "id": job.get("id"),
                        "title": job.get("title"),
                        "company": job.get("company"),
                        "salary": job.get("salary"),
                        "url": url,
                        "applied_at": datetime.now().isoformat(),
                        "status": status,
                        "proof": res.get("proof", "")
                    }
                    save_applied_history(applied_dict)
            elif status == "ALREADY_APPLIED":
                consecutive_fails = 0
                session_report["skipped_counts"]["already_applied"] += 1
                session_report["skipped_details"].append({"url": url, "title": job.get("title", ""), "reason": "Đã ứng tuyển trước đó"})
                applied_dict[url] = {
                    "id": job.get("id"),
                    "title": job.get("title"),
                    "company": job.get("company"),
                    "salary": job.get("salary"),
                    "url": url,
                    "applied_at": datetime.now().isoformat(),
                    "status": status,
                    "proof": res.get("proof", "")
                }
                save_applied_history(applied_dict)
            elif status in ["NO_APPLY_BUTTON", "NO_BUTTON", "APPLICATION_CLOSED", "EXPIRED"]:
                consecutive_fails += 1
                session_report["skipped_counts"]["expired"] += 1
                reason_txt = res.get("reason") or "Tin tuyển dụng đã đóng hoặc hết hạn"
                session_report["skipped_details"].append({"url": url, "title": job.get("title", ""), "reason": reason_txt})
                applied_dict[url] = {
                    "id": job.get("id"),
                    "title": job.get("title"),
                    "company": job.get("company"),
                    "salary": job.get("salary"),
                    "url": url,
                    "applied_at": datetime.now().isoformat(),
                    "status": "EXPIRED_OR_CLOSED",
                    "reason": reason_txt
                }
                save_applied_history(applied_dict)
                if consecutive_fails >= 5:
                    print("🛑 Circuit breaker: Đạt 5 lần không tìm thấy nút liên tiếp. Tạm dừng ca VietnamWorks.")
                    break
            else:
                consecutive_fails += 1
                err_info = {
                    "job": job,
                    "result": res,
                    "timestamp": datetime.now().isoformat()
                }
                err_file = os.path.join(ERRORS_DIR, f"error_{job.get('id', 'unknown')}.json")
                try:
                    with open(err_file, "w", encoding="utf-8") as f:
                        json.dump(err_info, f, ensure_ascii=False, indent=2)
                except Exception:
                    pass

                if status == "DAILY_LIMIT_REACHED":
                    session_report["skipped_counts"]["daily_limit"] += 1
                    session_report["skipped_details"].append({"url": url, "title": job.get("title", ""), "reason": "Đạt giới hạn nộp trong ngày"})
                    print("\n" + "🛑" * 38)
                    print("🛑 VIETNAMWORKS: ĐÃ ĐẠT GIỚI HẠN NỘP HỒ SƠ TRONG NGÀY (DAILY LIMIT)!")
                    print(f"🛑 Chi tiết thông báo: {res.get('reason')}")
                    print("🛑 Tự động dừng ca nộp hôm nay và bỏ qua các công việc còn lại.")
                    print("🛑" * 38 + "\n")
                    break
                else:
                    err_msg = str(res.get("error", status or "Lỗi nộp đơn"))
                    session_report["skipped_counts"]["errors"] += 1
                    session_report["skipped_details"].append({"url": url, "title": job.get("title", ""), "reason": err_msg})
                    if "net::ERR_FAILED" in err_msg:
                        applied_dict[url] = {
                            "id": job.get("id"),
                            "title": job.get("title"),
                            "company": job.get("company"),
                            "salary": job.get("salary"),
                            "url": url,
                            "applied_at": datetime.now().isoformat(),
                            "status": "URL_UNREACHABLE",
                            "reason": err_msg
                        }
                        save_applied_history(applied_dict)

            time.sleep(2)

        # Lưu session_report.json
        try:
            report_path = os.path.join(SCRIPT_DIR, "session_report.json")
            with open(report_path, "w", encoding="utf-8") as f:
                json.dump(session_report, f, indent=2, ensure_ascii=False)
            print(f"💾 Đã lưu báo cáo phiên VietnamWorks: {report_path}")
        except Exception as e:
            print(f"⚠️ Lỗi lưu session_report.json: {e}")

        browser.close()

    print(f"\n================ HOÀN THÀNH CA NỘP ĐƠN VIETNAMWORKS ================")
    print(f"✅ Đã xử lý thành công: {applied_count} việc làm")
    print(f"📊 Tổng số việc làm đã nộp tích lũy: {len(applied_dict)}")
    print(f"=====================================================================")
    return applied_count

if __name__ == "__main__":
    import argparse
    parser = argparse.ArgumentParser()
    parser.add_argument("--max", type=int, default=MAX_APPLIES_DEFAULT)
    parser.add_argument("--dry-run", action="store_true", default=DRY_RUN_DEFAULT)
    args = parser.parse_args()

    run_applier(max_applies=args.max, dry_run=args.dry_run)
