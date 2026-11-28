"""설치본 자체 점검: 창 없이 1~3차 도구를 샘플로 실제로 돌려 보고 결과를 JSON으로 남긴다.

    MiniHeaven.exe --selftest <샘플 폴더(tests/fixtures)> <결과.json> [--network]

설정은 임시 폴더를 쓰므로 사용자 설정을 건드리지 않는다. 문서 엔진·AI 모델이 없으면 실제로 받는다(처음 쓸 때와 같게).
화면 캡처·글자 수 세기·단위 변환(화면 안에서만 동작)은 빼고, 화면 녹화는 2초만 찍고 지운다.
프로그램 강제 제거는 목록 읽기만 한다(아무것도 지우지 않음).
--network 를 주면 다운로드 도구로 실제 영상(블렌더 재단 Big Buck Bunny, CC-BY)의 소리를 받는다.
"""

from __future__ import annotations

import json
import os
import shutil
import sys
import tempfile
import threading
import time
import traceback
from pathlib import Path


def run(fixtures: Path, report_file: Path, network: bool) -> int:
    home = Path(tempfile.mkdtemp(prefix="mh-selftest-home-"))
    os.environ["MINIHEAVEN_HOME"] = str(home)
    from .api import Api
    from .core import engines, media, paths, signatures, updater

    work = Path(tempfile.mkdtemp(prefix="mh-selftest-")) / "자체 점검 🧪"
    work.mkdir()
    for sub in ("media", "docs", "images"):
        for f in (fixtures / sub).iterdir():
            if f.is_file():
                shutil.copy2(f, work / f.name)
    w = lambda name: str(work / name)  # noqa: E731

    report: dict = {"version": paths.VERSION, "frozen": bool(getattr(sys, "frozen", False)), "root": str(paths.ROOT),
                    "engines_dir": str(paths.engines_dir()), "tools": {}, "engines": {}}
    # 사용자의 설정·다운로드·사진·동영상 폴더를 건드리지 않게: 설정은 임시 폴더, 결과는 모두 점검 폴더 안으로
    os.environ["MINIHEAVEN_HOME"] = str(work.parent / "설정")
    results = work.parent / "결과"
    results.mkdir()
    api = Api()
    api.set_settings({"output_mode": "folder", "output_folder": str(results)})
    tools = api.bootstrap()["tools"]
    report["tool_count"] = {f"tier{n}": len([m for m in tools if m["tier"] == n]) for n in (1, 2, 3)}

    # 처음 쓸 때 받는 문서 엔진
    t = time.time()
    install = updater.install_on_demand(["java", "libreoffice", "h2orestart", "model_isnet", "model_whisper", "model_mdx",
                                         "model_rvc", "model_supertonic", "model_spellfix", "model_diarize"])
    report["doc_engines"] = {"result": install, "seconds": round(time.time() - t)}

    cases = [
        ("media_trim", [w("가족 여행 🎉.mp4")], {"segments": [[1.0, 3.0]], "mode": "accurate"}),
        ("media_concat", [w("가족 여행 🎉.mp4"), w("회의 녹화.mov")], {}),
        ("media_convert", [w("회의 녹화.mov")], {"format": "mp3"}),
        ("audio_volume", [w("목소리 녹음.wav")], {"percent": 200}),
        ("audio_loudnorm", [w("노래 샘플.mp3")], {"target": "youtube"}),
        ("pdf_edit", [w("안내문 3쪽.pdf"), w("안내문 3쪽.pdf")], {}),
        ("pdf_convert", [w("안내문 3쪽.pdf")], {"target": "docx"}),
        ("doc_to_pdf", [w("여행 계획서.docx"), w("가계부 11월.xlsx"), w("모임 안내 발표.pptx"), w("보고서 예제.hwpx")], {}),
        ("hwp_convert", [w("표 예제.hwp")], {"target": "pdf"}),
        ("image_convert", [w("아이폰 사진.heic")], {"format": "jpg"}),
        ("image_convert_dicom", [w("가슴 CT 단면 🩻.dcm")], {"format": "png"}),
        ("image_resize", [w("아이폰 사진.heic")], {"mode": "target", "target_kb": 300}),
    ]
    if network:
        cases.insert(0, ("media_download", [], {"url": "https://www.youtube.com/watch?v=YE7VzlLtp-4", "format": "m4a"}))
        api.set_settings({"output_mode": "folder", "output_folder": str(work / "받은 파일")})

    album = work / "사진 모음"
    album.mkdir()
    for f in ("아이폰 사진.heic", "아이폰 세로 사진.heic"):
        shutil.copy2(work / f, album / f)
    cp949 = work / "주소록 (엑셀).csv"
    cp949.write_bytes("이름,전화\r\n홍길동,010-1234-5678\r\n".encode("cp949"))
    cp949_new = work / "주소록 (새).csv"
    cp949_new.write_bytes("이름,전화\r\n홍길동,010-9999-5678\r\n김영희,010-2222-3333\r\n".encode("utf-8"))
    big = work / "큰 영상 🎬.mp4"  # 압축할 만큼 큰 영상(20초 720p, 높은 화질)
    engines.capture("ffmpeg", [
        "-hide_banner", "-loglevel", "error", "-f", "lavfi", "-i", "testsrc2=size=1280x720:rate=30:duration=20",
        "-f", "lavfi", "-i", "sine=frequency=500:duration=20", "-c:v", "libx264", "-preset", "ultrafast", "-crf", "8",
        "-c:a", "aac", "-b:a", "192k", "-shortest", str(big),
    ], timeout=300)
    cases += [
        ("video_compress", [str(big)], {"target": "custom", "size_mb": 3}),
        ("video_gif", [w("가족 여행 🎉.mp4")], {"mode": "gif", "start": 1, "length": 2, "width": "320", "fps": "10"}),
        ("video_transform", [w("가족 여행 🎉.mp4")], {"rotate": "90"}),
        ("video_edit", [str(big)], {"segments": [[2, 6], [10, 14]], "rotate": "90", "speed": "1.5", "fade_in": 0.5,
                                    "audio_mode": "inst", "denoise": "light", "size": "custom", "size_mb": 1}),
        ("audio_fade", [w("목소리 녹음.wav")], {"fade_in": 1.0, "fade_out": 1.0}),
        ("audio_denoise", [w("목소리 녹음.wav")], {"strength": "medium"}),
        ("image_to_pdf", [w("아이폰 사진.heic"), w("아이폰 세로 사진.heic")], {"page": "a4", "margin": "small"}),
        ("pdf_compress", lambda: full["image_to_pdf"], {"strength": "strong"}),
        ("pdf_lock", [w("안내문 3쪽.pdf")], {"mode": "lock", "password": "점검1234"}),
        ("pdf_sign", [w("안내문 3쪽.pdf")], {"image": signatures.make_seal("홍길동")["image"], "pages": "last"}),
        ("image_privacy", [w("아이폰 사진.heic")], {"what": "all"}),
        ("image_watermark", [w("아이폰 사진.heic")], {"mode": "watermark", "text": "우리 가족 ©", "position": "br"}),
        ("image_bg_remove", [w("아이폰 세로 사진.heic")], {"background": "white"}),
        ("file_archive", [str(album), w("목소리 녹음.wav")], {"mode": "compress", "format": "7z", "password": "점검1234"}),
        ("file_archive_extract", lambda: full["file_archive"], {"mode": "extract", "password": "점검1234"}),
        ("photo_organize", [str(album)], {"action": "copy"}),
        ("qr_code", [], {"mode": "make", "text": "https://example.com/미니프로그램천국"}),
        ("qr_code_read", lambda: full["qr_code"], {"mode": "read"}),
        ("subtitle_generate", [w("한국어 말하기.wav")], {"language": "ko"}),
        ("transcribe", [w("한국어 말하기.wav")], {"format": "txt", "timestamps": True}),
        # 3차
        ("text_encoding", [str(cp949)], {"target": "utf8_bom"}),
        ("file_diff", [w("가계부 11월.xlsx"), w("가계부 11월 (옛 형식).xls")], {}),
        ("file_diff_text", [str(cp949), str(cp949_new)], {}),
        ("vocal_separate", [w("노래 샘플.mp3")], {"stems": "both", "quality": "fast"}),
        ("screen_record", [], {"target": "full", "format": "mp4", "review": False, "ready": False}),
        ("text_speak", [], {"text": "자체 점검 중이에요. 이 문장을 읽고 있어요.", "format": "mp3"}),
        # 원본 이름을 바꾸므로 맨 끝에(끝나고 되돌리기도 확인)
        ("file_rename", [w("아이폰 세로 사진.heic"), w("목소리 녹음.wav")], {"mode": "number", "name": "점검"}),
    ]

    full: dict[str, list[str]] = {}  # 도구별 결과의 전체 경로
    for name, inputs, options in cases:
        tool_id = name.removesuffix("_extract").removesuffix("_read").removesuffix("_text").removesuffix("_dicom")
        if tool_id == "screen_record":  # 2초 찍고 끝내기
            from .core import recorder

            def _stop_later() -> None:
                deadline = time.time() + 30
                while time.time() < deadline and not recorder.live.is_set():
                    time.sleep(0.1)
                time.sleep(2)
                recorder.request_stop()

            threading.Thread(target=_stop_later, daemon=True).start()
        t = time.time()
        try:
            api.clear_finished()
            if callable(inputs):
                inputs = inputs()
            jobs = api.run_tool(tool_id, inputs, options)
            api._queue.wait_all(900)
            ids = {j["id"] for j in jobs}
            done = [j for j in api.list_jobs() if j["id"] in ids]
            full[name] = [o for j in done for o in j["outputs"]]
            report["tools"][name] = {
                "ok": all(j["state"] == "done" for j in done) and all(j["outputs"] for j in done),
                "outputs": [Path(o).name for j in done for o in j["outputs"]][:6],
                "notes": [j.get("note") for j in done if j.get("note")],
                "errors": [j["error"] for j in done if j["error"]],
                "seconds": round(time.time() - t, 1),
            }
        except Exception:
            report["tools"][name] = {"ok": False, "errors": [traceback.format_exc()]}
    if "file_rename" in report["tools"]:
        report["tools"]["file_rename"]["undo"] = api.rename_undo()
    if "image_convert" in report["tools"] and report["tools"]["image_convert"]["ok"]:
        out = Path(full["image_convert"][0])
        from PIL import Image

        with Image.open(out) as im:
            report["tools"]["image_convert"]["model"] = im.getexif().get(272)
    if "media_trim" in report["tools"] and report["tools"]["media_trim"]["ok"]:
        report["tools"]["media_trim"]["duration"] = media.probe(full["media_trim"][0])["duration"]
    if report["tools"].get("subtitle_generate", {}).get("ok"):
        report["tools"]["subtitle_generate"]["text"] = Path(full["subtitle_generate"][0]).read_text(encoding="utf-8-sig")[:400]
    from .core import speech

    report["stt_device"] = speech._device
    from .core import recorder, uninstall

    report["record_encoder"] = recorder.encoder_info()
    try:  # 보이스 모델용 부품: 제한된 읽기로 HuBERT 를 틀에 채우고, 음높이 분석을 정답 아는 소리로
        import numpy as np

        from .core import voice

        tone = (0.3 * np.sin(2 * np.pi * 220 * np.arange(32000) / 16000)).astype(np.float32)
        f0 = voice.pitch(tone)
        report["voice_parts"] = {"hubert": list(voice.features(tone).shape), "pitch_hz": round(float(np.median(f0[f0 > 0])), 1)}
    except Exception as exc:  # 점검 결과에 남긴다
        report["voice_parts"] = {"error": repr(exc)}
    try:  # 맞춤법 교정: 틀에 공식 가중치를 채워 실제로 고쳐 본다(원본과 같은 결과여야 함)
        from .core import spellfix

        fixed = spellfix.correct("그거 내가 할께요 집에왔다\n오늘 저녁에 같이 먹을수 있어?")
        report["spellfix"] = {"text": fixed["text"], "changes": len(fixed["changes"]),
                              "ok": fixed["text"] == "그거 내가 할게요 집에 왔다\n오늘 저녁에 같이 먹을 수 있어?"}
    except Exception as exc:
        report["spellfix"] = {"ok": False, "error": repr(exc)}
    try:  # 말한 사람 나누기: 한 사람이 말한 녹음 → 한 사람
        from .core import diarize

        turns = diarize.diarize(speech._diarize_models(), speech._decode(Path(w("한국어 말하기.wav"))))
        report["diarize"] = {"turns": len(turns), "speakers": len({t.speaker for t in turns}),
                             "ok": len(turns) > 0 and len({t.speaker for t in turns}) == 1}
    except Exception as exc:
        report["diarize"] = {"ok": False, "error": repr(exc)}
    programs = uninstall.list_programs()  # 읽기만
    report["uninstall_list"] = {"count": len(programs), "broken": sum(1 for p in programs if p.problems),
                                "protected": sum(1 for p in programs if p.protected)}
    if "screen_record" in full:  # 찍힌 화면은 남기지 않는다
        for o in full["screen_record"]:
            Path(o).unlink(missing_ok=True)
    report["engines"] = {e["id"]: e["version"] for e in engines.status()}
    from .core import hwp

    report["hwp_mode"] = hwp.mode()
    report["all_ok"] = (all(v["ok"] for v in report["tools"].values()) and "error" not in report.get("voice_parts", {})
                        and report["spellfix"]["ok"] and report["diarize"]["ok"])
    report_file.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    api._media.stop()
    return 0 if report["all_ok"] else 1


def main(argv: list[str]) -> int:
    fixtures, report = Path(argv[0]), Path(argv[1])
    return run(fixtures, report, "--network" in argv[2:])
