#!/usr/bin/env python3
"""fx-gap 아이콘·OG 이미지 생성 (로컬 1회 실행)."""
from pathlib import Path
from PIL import Image, ImageDraw, ImageFont

ROOT = Path(__file__).resolve().parent
A = ROOT / "assets"
F = Path("/workspace/work/fonts")


def font(name, size):
    p = F / name
    if p.exists():
        return ImageFont.truetype(str(p), size)
    return ImageFont.load_default()


def rounded_mask(size, r):
    m = Image.new("L", (size, size), 0)
    d = ImageDraw.Draw(m)
    d.rounded_rectangle([0, 0, size - 1, size - 1], radius=r, fill=255)
    return m


def make_icon(size):
    s = size * 4
    img = Image.new("RGBA", (s, s), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    d.rounded_rectangle([0, 0, s - 1, s - 1], radius=int(s * 0.22), fill=(7, 10, 16, 255))
    cx = cy = s // 2
    r1 = int(s * 0.355)
    d.ellipse([cx - r1, cy - r1, cx + r1, cy + r1], fill=(10, 20, 38, 255), outline=(47, 107, 255, 255), width=int(s * 0.037))
    r2 = int(s * 0.285)
    d.ellipse([cx - r2, cy - r2, cx + r2, cy + r2], outline=(245, 179, 53, 255), width=max(2, int(s * 0.018)))
    f = font("Pretendard-ExtraBold.otf", int(s * 0.46))
    t = "M"
    bb = d.textbbox((0, 0), t, font=f)
    d.text((cx - (bb[2] - bb[0]) / 2 - bb[0], cy - (bb[3] - bb[1]) / 2 - bb[1] - s * 0.01), t, font=f, fill=(244, 248, 255, 255))
    return img.resize((size, size), Image.LANCZOS)


def make_og():
    W, H = 1200, 630
    img = Image.new("RGB", (W, H), (7, 10, 16))
    d = ImageDraw.Draw(img)
    # 배경 글로우
    for i in range(240, 0, -8):
        a = int(26 * (1 - i / 240))
        d.ellipse([W // 2 - i * 3, -i * 2, W // 2 + i * 3, i * 1.2], fill=(11 + a // 3, 18 + a, 30 + a * 2))

    # 로고
    icon = make_icon(96).convert("RGBA")
    img.paste(icon, (72, 60), icon)
    f_brand = font("Pretendard-Bold.otf", 34)
    d.text((186, 78), "Max Drive", font=f_brand, fill=(225, 235, 250))
    f_small = font("Pretendard-SemiBold.otf", 24)
    d.text((186, 120), "실시간 환율 · 은행 GAP 비교", font=f_small, fill=(130, 150, 175))

    f_h1 = font("Pretendard-ExtraBold.otf", 56)
    d.text((72, 196), "8개 은행 환율, GAP으로", font=f_h1, fill=(240, 246, 255))
    d.text((72, 264), "한 화면에서 비교", font=f_h1, fill=(240, 246, 255))

    f_h2 = font("Pretendard-Medium.otf", 24)
    d.text((72, 356), "달러 · 엔화(100엔) · 유로", font=f_h2, fill=(150, 170, 195))
    d.text((72, 392), "실시간 시장 환율 vs 은행 기준환율", font=f_h2, fill=(150, 170, 195))

    # 미니 표
    banks = [("KEB하나", "1327.00", "-1.69"), ("국민은행", "1326.00", "-0.69"), ("신한은행", "1328.70", "-3.39")]
    x0, y0 = 712, 214
    d.rounded_rectangle([x0, y0, x0 + 430, y0 + 300], radius=18, fill=(17, 24, 35), outline=(29, 39, 52), width=2)
    f_th = font("Pretendard-SemiBold.otf", 19)
    f_td = font("Pretendard-Bold.otf", 24)
    d.text((x0 + 24, y0 + 22), "은행", font=f_th, fill=(125, 139, 157))
    d.text((x0 + 170, y0 + 22), "기준환율", font=f_th, fill=(125, 139, 157))
    d.text((x0 + 330, y0 + 22), "GAP", font=f_th, fill=(125, 139, 157))
    d.text((x0 + 24, y0 + 62), "1324.97", font=font("Pretendard-ExtraBold.otf", 40), fill=(90, 169, 255))
    d.text((x0 + 200, y0 + 72), "실시간 USD-KRW", font=f_th, fill=(125, 139, 157))
    for i, (n, b, g) in enumerate(banks):
        y = y0 + 140 + i * 50
        d.line([x0 + 20, y - 12, x0 + 410, y - 12], fill=(29, 39, 52), width=1)
        d.text((x0 + 24, y), n, font=f_td, fill=(210, 222, 238))
        d.text((x0 + 150, y), b, font=f_td, fill=(240, 246, 255))
        d.text((x0 + 330, y), g, font=f_td, fill=(90, 169, 255))

    f_foot = font("Pretendard-SemiBold.otf", 24)
    d.text((72, 545), "at6dole3-cmyk.github.io/fx-gap", font=f_foot, fill=(100, 120, 145))
    img.save(A / "og-image.png", optimize=True)


if __name__ == "__main__":
    A.mkdir(parents=True, exist_ok=True)
    make_icon(512).save(A / "icon-512.png")
    make_icon(192).save(A / "icon-192.png")
    make_icon(180).save(A / "apple-touch-icon.png")
    make_og()
    print("icons + og-image 생성 완료")
