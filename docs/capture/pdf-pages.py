# PDF를 페이지별 PNG로 렌더한다(검수용). 글꼴 포함 여부와 책갈피 수도 출력한다.
# 사용: uv run --no-project --with pymupdf python docs/capture/pdf-pages.py <pdf> <출력 폴더> [dpi]
import sys
from pathlib import Path

import pymupdf

pdf, out = Path(sys.argv[1]), Path(sys.argv[2])
dpi = int(sys.argv[3]) if len(sys.argv) > 3 else 80
out.mkdir(parents=True, exist_ok=True)
doc = pymupdf.open(pdf)
fonts = sorted({f[3] for p in doc for f in p.get_fonts()})
print(f"pages={doc.page_count} bookmarks={len(doc.get_toc())}")
print("fonts:", ", ".join(fonts))
for i, page in enumerate(doc, 1):
    page.get_pixmap(dpi=dpi).save(out / f"p{i:02d}.png")
