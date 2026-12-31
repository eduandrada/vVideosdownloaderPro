"""
Automated real-world verification suite for vVideosdownloaderPro v4.0.0.
Tests runtime probes, URL sanitization, error diagnostics, security guards,
FastAPI routes/CORS/PNA/Range delivery, and REAL YouTube downloads verified
with FFprobe/FFmpeg + SHA-256.
"""

import asyncio
import json
import sys
import tempfile
import unittest
from pathlib import Path

BACKEND_DIR = Path(__file__).resolve().parent.parent
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from fastapi.testclient import TestClient  # noqa: E402

from config import APP_VERSION, TEMP_DIR, is_safe_public_url  # noqa: E402
from main import app  # noqa: E402
from services.converter import converter  # noqa: E402
from services.diagnostics import classify_raw_error  # noqa: E402
from services.extractor import extractor  # noqa: E402
from services.runtime_probe import probe_runtime_capabilities  # noqa: E402
from services.session_checker import filter_and_deduplicate_netscape_cookies  # noqa: E402
from services.task_manager import task_manager  # noqa: E402
from services.url_sanitizer import sanitize_media_url  # noqa: E402
from services.validator import is_path_within_temp, validate_media_file  # noqa: E402


class TestV4Suite(unittest.TestCase):
    def test_01_runtime_probe(self):
        report = probe_runtime_capabilities(force=True)
        self.assertTrue(report["yt_dlp_version"])
        self.assertTrue(report["ffmpeg"]["executable"], "FFmpeg debe ser ejecutable")
        self.assertTrue(len(report["working_js_runtime_names"]) >= 1, "Se requiere Deno o Node.js operativo")
        self.assertIn("po_token_provider", report)
        print("[PASS] 01 Runtime probe:", json.dumps({
            "yt_dlp": report["yt_dlp_version"],
            "js_runtimes": report["working_js_runtime_names"],
            "ffmpeg_ok": report["ffmpeg"]["executable"],
            "po_token": report["po_token_provider"]["status"],
        }))

    def test_02_url_sanitization(self):
        self.assertEqual(
            sanitize_media_url("https://youtu.be/jNQXAC9IVRw?si=abc123&t=5"),
            "https://www.youtube.com/watch?v=jNQXAC9IVRw",
        )
        self.assertEqual(
            sanitize_media_url("https://www.youtube.com/watch?v=jNQXAC9IVRw&list=RD123&start_radio=1&index=2"),
            "https://www.youtube.com/watch?v=jNQXAC9IVRw",
        )
        self.assertEqual(
            sanitize_media_url("https://www.youtube.com/shorts/jNQXAC9IVRw?feature=share"),
            "https://www.youtube.com/shorts/jNQXAC9IVRw",
        )
        self.assertEqual(
            sanitize_media_url("https://www.youtube.com/live/jNQXAC9IVRw?si=xyz"),
            "https://www.youtube.com/watch?v=jNQXAC9IVRw",
        )
        self.assertEqual(
            sanitize_media_url("https://www.youtube.com/embed/jNQXAC9IVRw"),
            "https://www.youtube.com/watch?v=jNQXAC9IVRw",
        )
        print("[PASS] 02 URL sanitization (watch, youtu.be, shorts, live, embed, dirty params)")

    def test_03_diagnostics_classification(self):
        cases = [
            ("PO Token required for this format", "YOUTUBE_PO_TOKEN_PROVIDER_MISSING"),
            ("No supported JavaScript runtime could be found", "YOUTUBE_JS_RUNTIME_MISSING"),
            ("This video is private", "YOUTUBE_VIDEO_PRIVATE"),
            ("Requested format is not available", "YOUTUBE_FORMAT_UNAVAILABLE"),
            ("HTTP Error 403: Forbidden", "YOUTUBE_HTTP_403"),
            ("Sign in to confirm you're not a bot", "YOUTUBE_IP_RESTRICTED"),
            ("Read timed out", "NETWORK_TIMEOUT"),
            ("ffmpeg error code 1", "FFMPEG_CONVERSION_FAILED"),
            ("Validación FFprobe fallida", "FILE_VALIDATION_FAILED"),
            ("Descarga cancelada", "DOWNLOAD_INTERRUPTED"),
        ]
        for raw, expected in cases:
            code, _, diag = classify_raw_error(raw)
            self.assertEqual(code, expected, f"Expected {expected} for {raw}, got {code}")
            self.assertTrue(diag["what_happened"] and diag["user_action"])
        print(f"[PASS] 03 Diagnostics catalog ({len(cases)} canonical codes verified)")

    def test_04_security_ssrf_cookies_path_traversal(self):
        self.assertFalse(is_safe_public_url("http://127.0.0.1:8000/api/health"))
        self.assertFalse(is_safe_public_url("http://169.254.169.254/latest/meta-data/"))
        self.assertFalse(is_safe_public_url("file:///etc/passwd"))
        self.assertTrue(is_safe_public_url("https://www.youtube.com/watch?v=jNQXAC9IVRw"))

        self.assertFalse(is_path_within_temp(Path(__file__)))
        self.assertTrue(is_path_within_temp(TEMP_DIR / "sample.mp4"))

        sample_cookies = (
            "# Netscape HTTP Cookie File\n"
            ".youtube.com\tTRUE\t/\tTRUE\t1999999999\tSAPISID\tvalid_tok\n"
            ".github.com\tTRUE\t/\tTRUE\t1999999999\tuser_session\tmust_drop\n"
            ".youtube.com\tTRUE\t/\tTRUE\t1000\tEXPIRED\told\n"
        )
        cleaned, stats = filter_and_deduplicate_netscape_cookies(sample_cookies)
        self.assertEqual(stats["kept"], 1)
        self.assertEqual(stats["dropped_unrelated"], 1)
        self.assertEqual(stats["dropped_expired"], 1)
        self.assertNotIn("github.com", cleaned)
        print("[PASS] 04 Security (SSRF, path traversal, media-only cookie filter)")

    def test_05_validator_rejects_corrupt_or_empty_files(self):
        with tempfile.NamedTemporaryFile(dir=TEMP_DIR, suffix=".mp4", delete=False) as tf:
            empty_path = Path(tf.name)
        with tempfile.NamedTemporaryFile(dir=TEMP_DIR, suffix=".mp4", delete=False) as tf2:
            tf2.write(b"not a real video file 1234567890")
            corrupt_path = Path(tf2.name)
        try:
            with self.assertRaises(RuntimeError):
                asyncio.run(validate_media_file(empty_path, expect_video=True))
            with self.assertRaises(RuntimeError):
                asyncio.run(validate_media_file(corrupt_path, expect_video=True))
        finally:
            empty_path.unlink(missing_ok=True)
            corrupt_path.unlink(missing_ok=True)
        print("[PASS] 05 Validator strictly rejects 0-byte and corrupt files")

    def test_06_real_youtube_analysis_and_formats(self):
        # Official public video: "Me at the zoo" (19s) via dirty youtu.be URL
        data = asyncio.run(
            extractor.analyze_url("https://youtu.be/jNQXAC9IVRw?si=test123&list=RD1", bypass_cache=True)
        )
        self.assertIn("zoo", data["title"].lower())
        self.assertGreater(len(data["video_formats"]), 0)
        self.assertGreater(len(data["audio_formats"]), 0)
        self.assertIn("vcodec", data["video_formats"][0])

        # HD / 4K public video analysis (verify real codecs & separated tracks flag)
        hd_data = asyncio.run(
            extractor.analyze_url("https://www.youtube.com/watch?v=P5XJLD1XFu4", bypass_cache=True)
        )
        heights = [f["height"] for f in hd_data["video_formats"]]
        self.assertTrue(any(h >= 1080 for h in heights), f"Expected >=1080p format, got {heights}")
        print(f"[PASS] 06 Real YouTube analysis OK | zoo formats={len(data['video_formats'])} | HD max={max(heights)}p")

    def test_07_real_youtube_download_mp4_and_mp3_verified(self):
        # Real download + MP4 conversion + FFprobe/FFmpeg integrity + SHA-256 on 19s public video
        src_video, info = asyncio.run(
            extractor.download_media("https://www.youtube.com/watch?v=jNQXAC9IVRw", extract_audio=False)
        )
        mp4_out = asyncio.run(
            converter.convert_video(src_video, output_format="mp4", duration_estimate=float(info.get("duration") or 19))
        )
        v_report = asyncio.run(validate_media_file(mp4_out, expect_video=True, expect_audio=True, compute_hash=True))
        self.assertTrue(v_report["valid"])
        self.assertTrue(v_report["has_video"] and v_report["has_audio"])
        self.assertGreater(v_report["size_bytes"], 50_000)
        self.assertGreater(v_report["duration"], 10.0)
        self.assertEqual(len(v_report["sha256"]), 64)

        # Real MP3 320kbps extraction + integrity validation
        mp3_out = asyncio.run(
            converter.convert_audio(src_video, output_format="mp3", bitrate="320k", metadata={"title": info.get("title"), "duration": info.get("duration")})
        )
        a_report = asyncio.run(validate_media_file(mp3_out, expect_video=False, expect_audio=True, compute_hash=True))
        self.assertTrue(a_report["valid"])
        self.assertTrue(a_report["has_audio"])
        self.assertGreater(a_report["size_bytes"], 50_000)
        self.assertGreater(a_report["duration"], 10.0)

        print("[PASS] 07 Real MP4 + MP3 download verified:", json.dumps({
            "mp4_bytes": v_report["size_bytes"],
            "mp4_duration": v_report["duration"],
            "mp4_codecs": f"{v_report['vcodec']}/{v_report['acodec']}",
            "mp4_sha256": v_report["sha256"][:16],
            "mp3_bytes": a_report["size_bytes"],
            "mp3_duration": a_report["duration"],
            "mp3_codec": a_report["acodec"],
        }))

        # Test HTTP Range + X-File-SHA256 delivery via FastAPI TestClient
        tid = "test-verified-delivery-v4"
        asyncio.run(task_manager.create_task(tid, {"url": "https://www.youtube.com/watch?v=jNQXAC9IVRw"}))
        asyncio.run(task_manager.update_task(
            tid,
            status="completed",
            progress=100,
            file_path=str(mp4_out),
            filename="me_at_the_zoo.mp4",
            file_size=v_report["size_bytes"],
            sha256=v_report["sha256"],
            validation=v_report,
        ))
        client = TestClient(app)
        r_health = client.get("/api/health")
        self.assertEqual(r_health.status_code, 200)
        self.assertEqual(r_health.json()["version"], APP_VERSION)

        r_pna = client.options(
            "/api/analyze",
            headers={
                "Origin": "https://vvideosdownloaderpro.onrender.com",
                "Access-Control-Request-Method": "POST",
                "Access-Control-Request-Private-Network": "true",
            },
        )
        self.assertEqual(r_pna.status_code, 200)
        self.assertEqual(r_pna.headers.get("access-control-allow-private-network"), "true")

        r_task = client.get(f"/api/tasks/{tid}")
        self.assertEqual(r_task.status_code, 200)
        self.assertEqual(r_task.json()["sha256"], v_report["sha256"])

        r_range = client.get(f"/api/file/{tid}", headers={"Range": "bytes=0-1023"})
        self.assertEqual(r_range.status_code, 206)
        self.assertEqual(len(r_range.content), 1024)
        self.assertEqual(r_range.headers.get("x-file-sha256"), v_report["sha256"])
        print("[PASS] 08 FastAPI delivery verified (206 Partial Content Range + X-File-SHA256 + PNA CORS)")

        # Cleanup temporary test artifacts
        for p in (src_video, mp4_out, mp3_out):
            try:
                p.unlink(missing_ok=True)
            except Exception:
                pass


if __name__ == "__main__":
    unittest.main(verbosity=2)
