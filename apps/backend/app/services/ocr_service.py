import json
import platform
from pathlib import Path

from app.core.config import settings


class OcrService:
    """Offline OCR with PaddleOCR preference and macOS Vision fallback for development."""
    def available_engines(self) -> list[dict]:
        engines = []
        try:
            import paddleocr  # noqa: F401
            engines.append({"id": "paddle", "name": "PaddleOCR", "available": True, "offline": True})
        except ImportError:
            engines.append({"id": "paddle", "name": "PaddleOCR", "available": False, "offline": True, "note": "桌面包使用 Python 3.12 运行时安装"})
        if platform.system() == "Darwin":
            try:
                import ocrmac  # noqa: F401
                engines.append({"id": "vision", "name": "macOS Vision OCR", "available": True, "offline": True})
            except ImportError:
                pass
        return engines

    def process_file(self, path: Path, source_file_id: str) -> dict:
        suffix = path.suffix.lower()
        if suffix == ".pdf":
            return self._process_pdf(path, source_file_id)
        if suffix in {".jpg", ".jpeg", ".png"}:
            return self._process_images([path], source_file_id)
        raise ValueError("OCR仅支持 PDF、JPG、PNG")

    def load_result(self, source_file_id: str) -> dict | None:
        path = settings.ocr_dir / f"{source_file_id}.json"
        if not path.exists():
            return None
        return json.loads(path.read_text(encoding="utf-8"))

    def _process_pdf(self, path: Path, source_file_id: str) -> dict:
        import pdfplumber
        images = []
        with pdfplumber.open(path) as pdf:
            for index, page in enumerate(pdf.pages, start=1):
                image_path = settings.ocr_dir / f"{source_file_id}_page_{index}.png"
                page.to_image(resolution=220).save(image_path, format="PNG")
                images.append(image_path)
        result = self._process_images(images, source_file_id)
        result["page_count"] = len(images)
        return result

    def _process_images(self, paths: list[Path], source_file_id: str) -> dict:
        pages = []
        for index, path in enumerate(paths, start=1):
            prepared = self._preprocess(path, source_file_id, index)
            lines = self._recognize(prepared)
            pages.append({"page": index, "image_path": str(prepared), "lines": lines, "text": "\n".join(item["text"] for item in lines)})
        all_lines = [item for page in pages for item in page["lines"]]
        result = {"engine": self._engine_name(), "pages": pages, "page_count": len(pages), "average_confidence": round(sum(item["confidence"] for item in all_lines) / len(all_lines), 4) if all_lines else 0}
        output = settings.ocr_dir / f"{source_file_id}.json"
        output.write_text(json.dumps(result, ensure_ascii=False), encoding="utf-8")
        result["result_path"] = str(output)
        return result

    def _preprocess(self, path: Path, source_file_id: str, page: int) -> Path:
        import cv2
        image = cv2.imread(str(path))
        if image is None:
            raise ValueError("无法读取图像")
        gray = cv2.cvtColor(image, cv2.COLOR_BGR2GRAY)
        gray = cv2.fastNlMeansDenoising(gray, None, 10, 7, 21)
        binary = cv2.adaptiveThreshold(gray, 255, cv2.ADAPTIVE_THRESH_GAUSSIAN_C, cv2.THRESH_BINARY, 31, 9)
        output = settings.ocr_dir / f"{source_file_id}_prepared_{page}.png"
        cv2.imwrite(str(output), binary)
        return output

    def _engine_name(self) -> str:
        return "PaddleOCR" if any(item["id"] == "paddle" and item["available"] for item in self.available_engines()) else "macOS Vision OCR"

    def _recognize(self, path: Path) -> list[dict]:
        try:
            from paddleocr import PaddleOCR
            ocr = PaddleOCR(lang="ch", use_doc_orientation_classify=False, use_doc_unwarping=False, use_textline_orientation=False)
            result = ocr.predict(str(path))
            lines = []
            for page in result:
                texts = page.get("rec_texts", [])
                scores = page.get("rec_scores", [])
                for text, confidence in zip(texts, scores):
                    if text:
                        lines.append({"text": str(text), "confidence": float(confidence), "box": None})
            return lines
        except ImportError:
            if platform.system() != "Darwin":
                raise RuntimeError("当前运行时没有可用OCR引擎；正式桌面包请使用随包 PaddleOCR 运行时")
            from ocrmac import ocrmac
            ocr = ocrmac.OCR(str(path), recognition_level="accurate", language_preference=["zh-Hans", "en-US"])
            return [{"text": text, "confidence": float(confidence), "box": list(box)} for text, confidence, box in ocr.recognize(px=True) if text.strip()]


ocr_service = OcrService()
