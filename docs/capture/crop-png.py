# 캡처 PNG에서 영역을 잘라 새 파일로 저장한다(원본은 그대로). 좌표는 CSS px, 배율은 캡처의 deviceScaleFactor.
# 사용: uv run --no-project --with pillow python docs/capture/crop-png.py <원본> <출력> <x> <y> <폭> <높이> [배율=2]
import sys

from PIL import Image

src, out, *nums = sys.argv[1:]
x, y, w, h = (int(n) for n in nums[:4])
s = int(nums[4]) if len(nums) > 4 else 2
Image.open(src).crop((x * s, y * s, (x + w) * s, (y + h) * s)).save(out)
print(out)
