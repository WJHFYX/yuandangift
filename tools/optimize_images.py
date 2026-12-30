"""生成 WebP 副本和响应式图片索引。原图保持不变。

运行 python tools/optimize_images.py，需要 Pillow（支持 WebP）。
"""
from pathlib import Path
from PIL import Image, ImageOps, features
import hashlib
import json
import re

ROOT = Path(__file__).resolve().parents[1]
IMAGES = ROOT / "images"
OUT = IMAGES / "optimized"
OUT.mkdir(exist_ok=True)
if not features.check("webp"):
    raise SystemExit("Pillow 缺少 WebP 支持")
manifest = {}
original_bytes = full_bytes = variant_bytes = 0
files = sorted(p for p in IMAGES.rglob("*") if p.is_file()
               and OUT not in p.parents and p.suffix.lower() in {".jpg", ".jpeg", ".png", ".webp"})
for path in files:
    rel = path.relative_to(ROOT).as_posix()
    original_bytes += path.stat().st_size
    with Image.open(path) as source:
        image = ImageOps.exif_transpose(source)
        image.load()
        alpha = "A" in image.getbands() or "transparency" in image.info
        image = image.convert("RGBA" if alpha else "RGB")
        width, height = image.size
        key = hashlib.sha256(rel.encode()).hexdigest()[:16]
        full = OUT / (key + ".webp")
        icc = source.info.get("icc_profile")
        options = {"format": "WEBP", "method": 6}
        if icc:
            options["icc_profile"] = icc
        if alpha:
            image.save(full, lossless=True, **options)
        else:
            image.save(full, quality=90, **options)
        # 如果副本更大，直接使用原图。
        if full.stat().st_size >= path.stat().st_size:
            full.unlink()
            full_bytes += path.stat().st_size
            continue
        full_bytes += full.stat().st_size
        variants = []
        if not alpha:
            for target in (480, 960, 1600):
                if target >= width:
                    continue
                resized = image.resize((target, max(1, round(height * target / width))), Image.Resampling.LANCZOS)
                dest = OUT / f"{key}-{target}.webp"
                resized.save(dest, quality=87, **options)
                variant_bytes += dest.stat().st_size
                variants.append({"width": target, "src": "./" + dest.relative_to(ROOT).as_posix()})
        manifest[rel] = {"src": "./" + full.relative_to(ROOT).as_posix(),
                         "width": width, "height": height, "variants": variants}
html_path = ROOT / "index.html"
html = html_path.read_text(encoding="utf-8")
payload = json.dumps(manifest, ensure_ascii=False, separators=(",", ":")).replace("<", "\\u003c")
pattern = r'(<script id="imageManifest" type="application/json">).*?(</script>)'
if re.search(pattern, html, re.S):
    html = re.sub(pattern, lambda m: m[1] + payload + m[2], html, count=1, flags=re.S)
else:
    marker = '<script id="savedConfig"'
    html = html.replace(marker, '<script id="imageManifest" type="application/json">' + payload + '</script>\n' + marker, 1)
html_path.write_text(html, encoding="utf-8")
print(f"Images: {len(files)}; optimized: {len(manifest)}")
print(f"Original bytes: {original_bytes}; full optimized bytes: {full_bytes}; responsive variants bytes: {variant_bytes}")
