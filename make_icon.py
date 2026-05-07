"""아이콘(icon.ico) 생성 스크립트 - 한 번만 실행하면 됩니다."""
from PIL import Image, ImageDraw


def make_icon(path="icon.ico", size=256):
    img = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    draw = ImageDraw.Draw(img)

    # 배경 원형 그라데이션 느낌(단색 + 외곽)
    cx, cy, r = size // 2, size // 2, size // 2 - 4
    draw.ellipse([cx - r, cy - r, cx + r, cy + r], fill=(30, 30, 46, 255))
    draw.ellipse([cx - r, cy - r, cx + r, cy + r], outline=(122, 162, 247, 255), width=6)

    # 음표 (♪) 그리기
    note_color = (249, 226, 175, 255)  # 노랑
    # 음표 머리(타원)
    head_w, head_h = size * 0.28, size * 0.22
    head_x = size * 0.34
    head_y = size * 0.55
    draw.ellipse(
        [head_x, head_y, head_x + head_w, head_y + head_h],
        fill=note_color,
    )
    # 음표 기둥(stem)
    stem_x = head_x + head_w - size * 0.04
    stem_top = size * 0.22
    stem_bottom = head_y + head_h * 0.5
    draw.rectangle(
        [stem_x, stem_top, stem_x + size * 0.04, stem_bottom],
        fill=note_color,
    )
    # 깃발(flag)
    flag_pts = [
        (stem_x + size * 0.04, stem_top),
        (stem_x + size * 0.22, stem_top + size * 0.08),
        (stem_x + size * 0.20, stem_top + size * 0.20),
        (stem_x + size * 0.04, stem_top + size * 0.14),
    ]
    draw.polygon(flag_pts, fill=(166, 227, 161, 255))  # 초록 깃발

    # 다중 사이즈 ico 저장
    sizes = [(256, 256), (128, 128), (64, 64), (48, 48), (32, 32), (16, 16)]
    img.save(path, format="ICO", sizes=sizes)
    print(f"아이콘 생성 완료: {path}")


if __name__ == "__main__":
    make_icon()
