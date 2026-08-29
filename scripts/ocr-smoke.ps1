$ErrorActionPreference = "Stop"
$url = if ($env:UMI_OCR_URL) { $env:UMI_OCR_URL } else { "http://127.0.0.1:1224" }
& .\.venv-win\Scripts\python.exe -m scripts.ocr_smoke --url $url
