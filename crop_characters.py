import os
import shutil
from PIL import Image

FOLDER = os.path.join("Static", "characters")
BACKUP = "characters_backup"
PAD = 0.04          # 4% gap character ke charon taraf
MAX_SIDE = 700      # itne se bada nahi

if not os.path.isdir(FOLDER):
    raise SystemExit(f"Folder nahi mila: {FOLDER}  (project ke root se chalao)")

os.makedirs(BACKUP, exist_ok=True)

for name in sorted(os.listdir(FOLDER)):
    if not name.lower().endswith(".png"):
        continue
    path = os.path.join(FOLDER, name)
    backup_path = os.path.join(BACKUP, name)
    if not os.path.exists(backup_path):            # pehla original hi bachao
        shutil.copy2(path, backup_path)

    img = Image.open(backup_path).convert("RGBA")  # hamesha original se kaam
    alpha = img.getchannel("A").point(lambda v: 255 if v > 8 else 0)
    box = alpha.getbbox()

    if box is None:
        print(f"SKIP  {name}: poori image transparent hai")
        continue
    if alpha.getextrema() == (255, 255):
        print(f"WARN  {name}: background transparent nahi hai (pehle background hatao)")

    left, top, right, bottom = box
    pad = int(max(right - left, bottom - top) * PAD)
    left, top = max(0, left - pad), max(0, top - pad)
    right, bottom = min(img.width, right + pad), min(img.height, bottom + pad)
    img = img.crop((left, top, right, bottom))

    longest = max(img.size)
    if longest > MAX_SIDE:
        scale = MAX_SIDE / longest
        img = img.resize((round(img.width * scale), round(img.height * scale)), Image.LANCZOS)

    img.save(path, optimize=True)
    print(f"OK    {name}: {img.width}x{img.height}")

print("\nKhatam. Original photos 'characters_backup' folder mein safe hain.")