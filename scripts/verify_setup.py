import os
import sys

# Ensure root is in sys.path
BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, BASE_DIR)

from config import settings
from database.catalog_data import CATALOG_PROGRAMS
from services.deliverer import resolve_sku_pdf_path

CORE_SKUS = [(item["sku"], os.path.basename(item["pdf_path"])) for item in CATALOG_PROGRAMS]


def main():
    print("=" * 60)
    print("  BIRUKTAWIT BOT // PRE-FLIGHT VERIFICATION REPORT")
    print("=" * 60)

    print("\n1. CONFIGURATION & CREDENTIALS")
    has_token = bool(settings.BOT_TOKEN and not settings.BOT_TOKEN.startswith("1234567890"))
    print(f"  [{'OK' if has_token else 'WARN'}] Telegram Bot Token: {'Configured' if has_token else 'Default Placeholder'}")
    print(f"  [OK] Creator Brand: {settings.CREATOR_NAME} ({settings.CREATOR_HANDLE})")
    print(f"  [OK] Support Bot: @{settings.SUPPORT_BOT_USERNAME}")
    print(f"  [OK] Default Program Price: {settings.DEFAULT_PRICE_ETB} ETB")
    print(f"  [OK] Bank CBE: {settings.CBE_ACCOUNT} ({settings.CBE_ACCOUNT_HOLDER})")
    print(f"  [OK] Bank BOA: {settings.BOA_ACCOUNT} ({settings.BOA_ACCOUNT_HOLDER})")

    print("\n2. WELCOME MEDIA ASSETS")
    welcome_imgs = [
        "IMG_1591 (1)_opt.jpg",
        "Side-by-Side Fitness Progress Photo_opt.jpg",
        "Before and After_ Street to Gym_opt.jpg",
    ]
    for img_name in welcome_imgs:
        p = os.path.join(settings.resolved_image_dir, img_name)
        print(f"  [{'OK' if os.path.exists(p) else 'MISSING'}] {img_name}")

    print(f"\n3. OFFICIAL PDF DELIVERABLES ({len(CORE_SKUS)} Core Plans + 2 Free Guides)")
    pdf_dir = settings.resolved_pdf_dir
    os.makedirs(pdf_dir, exist_ok=True)

    present_count = 0
    free_guides = [
        "Free-Guide-ስብ-ማቅለጥ.pdf",
        "Free-Guide-ጡንቻ-ግንባታ.pdf",
    ]
    for free_guide in free_guides:
        guide_path = os.path.join(pdf_dir, free_guide)
        if os.path.exists(guide_path):
            present_count += 1
            print(f"  [OK] Free Guide: {free_guide} (Ready)")
        else:
            print(f"  [MISSING] Free Guide: {free_guide}")

    for sku, canonical in CORE_SKUS:
        found = resolve_sku_pdf_path(sku)
        if found:
            present_count += 1
            print(f"  [OK] {sku}: {os.path.basename(found)} (Ready)")
        else:
            print(f"  [WAITING] {sku}: {canonical} (Not uploaded yet)")

    print(f"\nPDF Summary: {present_count}/{len(CORE_SKUS) + len(free_guides)} files present in static/pdfs/")
    print("=" * 60)


if __name__ == "__main__":
    main()
