import os

import fitz  # PyMuPDF
import pymupdf  # 최신 권장 import 방식 (FutureWarning 해결)

pdf_path = r""
output_dir = "extracted_svgs"
os.makedirs(output_dir, exist_ok=True)

doc = pymupdf.open(pdf_path)
total_pages = len(doc)

# 2. 크롭 비율 설정 (0.0 ~ 1.0 사이 값)
LEFT_MARGIN = 0.025  # 좌측 외곽선 제외 (2.5%)
TOP_MARGIN = 0.030  # 상단 외곽선 제외 (3.0%)
RIGHT_MARGIN = 0.975  # 우측 외곽선 제외 (우측 2.5% 제거)
BOTTOM_LIMIT = 0.905  # 하단 도곽(표제란) 제외 (하단 9.5% 제거)

print(f"총 {total_pages}페이지 변환 시작...")

for i in range(total_pages):
    page = doc[i]

    # page.rect 대신 page.mediabox를 기준으로 시작점(x0, y0)과 폭/높이 계산
    mbox = page.mediabox

    # 페이지가 회전(90도 또는 270도)되어 있는지 확인
    if page.rotation in (90, 270):
        # 회전된 도면의 경우 MediaBox 기준 가로/세로 축이 반전되어 있으므로 변환 적용
        rot_mat = page.rotation_matrix
        derot_mat = page.derotation_matrix

        rect = page.rect
        visual_crop = pymupdf.Rect(
            rect.x0 + rect.width * LEFT_MARGIN,
            rect.y0 + rect.height * TOP_MARGIN,
            rect.x0 + rect.width * RIGHT_MARGIN,
            rect.y0 + rect.height * BOTTOM_LIMIT
        )
        # 화면 기준 좌표를 원본 MediaBox 좌표계로 역변환 후 교집합(&) 처리
        crop_rect = (visual_crop * derot_mat) & mbox
    else:
        crop_rect = pymupdf.Rect(
            mbox.x0 + mbox.width * LEFT_MARGIN,
            mbox.y0 + mbox.height * TOP_MARGIN,
            mbox.x0 + mbox.width * RIGHT_MARGIN,
            mbox.y0 + mbox.height * BOTTOM_LIMIT
        ) & mbox  # MediaBox 범위를 절대 벗어나지 않도록 안전장치 추가

    # 캔버스 축소 및 SVG 추출
    page.set_cropbox(crop_rect)
    svg_data = page.get_svg_image(text_as_path=True)

    out_filename = os.path.join(output_dir, f"page_{i + 1:03d}.svg")
    with open(out_filename, "w", encoding="utf-8") as f:
        f.write(svg_data)

    if (i + 1) % 50 == 0 or (i + 1) == total_pages:
        print(f"진행률: {i + 1} / {total_pages} 완료")

doc.close()
print("모든 변환이 완료되었습니다!")