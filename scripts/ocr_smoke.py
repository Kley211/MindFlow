import argparse
import tempfile
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

from apps.api.app.ocr import UmiOCRProvider


def create_sample(path: Path) -> None:
    image = Image.new("RGB", (1000, 260), "white")
    draw = ImageDraw.Draw(image)
    font_paths = [
        Path("C:/Windows/Fonts/arial.ttf"),
        Path("/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf"),
    ]
    font_path = next(
        (candidate for candidate in font_paths if candidate.exists()), None
    )
    font = (
        ImageFont.truetype(str(font_path), 72)
        if font_path
        else ImageFont.load_default()
    )
    draw.text((40, 70), "MindFlow OCR 408", fill="black", font=font)
    image.save(path)


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--url", default="http://127.0.0.1:1224")
    args = parser.parse_args()
    provider = UmiOCRProvider(args.url, timeout_seconds=30)
    if not provider.probe():
        raise SystemExit("Umi-OCR HTTP probe failed")
    with tempfile.TemporaryDirectory(prefix="mindflow-ocr-") as temp_dir:
        sample = Path(temp_dir) / "sample.png"
        create_sample(sample)
        result = provider.recognize(sample)
    text = result.pages[0].text.strip()
    if not result.success or not text:
        raise SystemExit("Umi-OCR returned no recognized text")
    print(f"provider={result.provider} text={text!r}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
