"""한글(HWP) 기본 모드용 Java 도구를 소스에서 만든다 → vendor/hwp2hwpx/

    python scripts/build_hwp2hwpx.py

hwp2hwpx(neolord0, Apache-2.0)는 바이너리를 배포하지 않아서, 정해 둔 커밋의 소스를 받아 컴파일한다.
의존하는 hwplib·hwpxlib(같은 저자, Apache-2.0)는 Maven Central에서 받고 SHA-1을 확인한다.
여기에 앱이 부르는 작은 진입점(MiniHeavenHwp.java)을 함께 컴파일한다:

    java -cp "vendor/hwp2hwpx/*" MiniHeavenHwp hwpx  입력.hwp  출력.hwpx
    java -cp "vendor/hwp2hwpx/*" MiniHeavenHwp text  입력.hwp|hwpx  출력.txt
    java -cp "vendor/hwp2hwpx/*" MiniHeavenHwp info  입력.hwp|hwpx            (암호·배포용 여부)

만든 jar는 저장소에 커밋해서 설치 파일에 넣는다(사용자 PC에서는 빌드하지 않음).
빌드에는 JDK(javac)가 필요하다. 실행에는 JRE만 있으면 된다.
"""

from __future__ import annotations

import hashlib
import io
import shutil
import subprocess
import sys
import tarfile
import tempfile
import urllib.request
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "vendor" / "hwp2hwpx"

HWP2HWPX_COMMIT = "2d63dacf48ba934011d66870c7c74c669bba2d8e"
MAVEN = "https://repo1.maven.org/maven2/kr/dogfoot"
LIBS = {"hwplib": "1.1.10", "hwpxlib": "1.0.9"}

MAIN = r"""
import java.io.*;
import java.nio.charset.StandardCharsets;
import kr.dogfoot.hwplib.object.HWPFile;
import kr.dogfoot.hwplib.reader.HWPReader;
import kr.dogfoot.hwplib.tool.textextractor.TextExtractMethod;
import kr.dogfoot.hwpxlib.object.HWPXFile;
import kr.dogfoot.hwpxlib.reader.HWPXReader;
import kr.dogfoot.hwpxlib.writer.HWPXWriter;
import kr.dogfoot.hwp2hwpx.Hwp2Hwpx;

/** 미니프로그램천국이 부르는 진입점. 실패하면 첫 줄에 ERROR 코드를 쓰고 1로 끝난다. */
public class MiniHeavenHwp {
    public static void main(String[] args) {
        try {
            String cmd = args[0], in = args[1];
            boolean hwpx = in.toLowerCase().endsWith(".hwpx");
            if (cmd.equals("info")) {
                if (hwpx) { System.out.println("OK hwpx"); return; }
                HWPFile f = HWPReader.fromFile(in);
                boolean pw = f.getFileHeader().hasPassword();
                boolean dist = f.getFileHeader().isDistribution();
                System.out.println("OK hwp password=" + pw + " distribution=" + dist);
            } else if (cmd.equals("hwpx")) {
                HWPFile f = HWPReader.fromFile(in);
                if (f.getFileHeader().hasPassword()) { System.out.println("ERROR encrypted"); System.exit(1); }
                HWPXFile x = Hwp2Hwpx.toHWPX(f);
                HWPXWriter.toFilepath(x, args[2]);
                System.out.println("OK");
            } else if (cmd.equals("text")) {
                String text;
                if (hwpx) {
                    HWPXFile x = HWPXReader.fromFilepath(in);
                    text = kr.dogfoot.hwpxlib.tool.textextractor.TextExtractor.extract(
                        x, kr.dogfoot.hwpxlib.tool.textextractor.TextExtractMethod.InsertControlTextBetweenParagraphText,
                        true, new kr.dogfoot.hwpxlib.tool.textextractor.TextMarks().lineBreakAnd("\n").paraSeparatorAnd("\n"));
                } else {
                    HWPFile f = HWPReader.fromFile(in);
                    if (f.getFileHeader().hasPassword()) { System.out.println("ERROR encrypted"); System.exit(1); }
                    text = kr.dogfoot.hwplib.tool.textextractor.TextExtractor.extract(f, TextExtractMethod.InsertControlTextBetweenParagraphText);
                }
                try (Writer w = new OutputStreamWriter(new FileOutputStream(args[2]), StandardCharsets.UTF_8)) {
                    w.write('﻿');  // 메모장에서 한글이 깨지지 않게 BOM
                    w.write(text);
                }
                System.out.println("OK");
            } else {
                System.out.println("ERROR usage");
                System.exit(2);
            }
        } catch (Throwable e) {
            System.out.println("ERROR failed " + e);
            System.exit(1);
        }
    }
}
"""


def fetch(url: str) -> bytes:
    with urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": "mini-heaven-build"}), timeout=60) as r:
        return r.read()


def maven_jar(name: str, version: str, dest: Path) -> Path:
    base = f"{MAVEN}/{name}/{version}/{name}-{version}"
    data = fetch(base + ".jar")
    want = fetch(base + ".jar.sha1").decode().split()[0].strip()
    if hashlib.sha1(data).hexdigest() != want:
        raise SystemExit(f"{name} 체크섬이 맞지 않아요")
    path = dest / f"{name}-{version}.jar"
    path.write_bytes(data)
    return path


def main() -> None:
    javac = shutil.which("javac")
    if not javac:
        raise SystemExit("JDK(javac)가 필요해요")
    with tempfile.TemporaryDirectory(prefix="mh-hwp2hwpx-") as tmp:
        work = Path(tmp)
        libs = [maven_jar(n, v, work) for n, v in LIBS.items()]
        src = fetch(f"https://codeload.github.com/neolord0/hwp2hwpx/tar.gz/{HWP2HWPX_COMMIT}")
        with tarfile.open(fileobj=io.BytesIO(src)) as tf:
            tf.extractall(work / "src", filter="data")
        [top] = list((work / "src").iterdir())
        java_files = [str(p) for p in (top / "src" / "main" / "java").rglob("*.java")]
        (work / "MiniHeavenHwp.java").write_text(MAIN, encoding="utf-8")
        java_files.append(str(work / "MiniHeavenHwp.java"))
        classes = work / "classes"
        cp = ";".join(str(p) for p in libs)
        subprocess.run([javac, "--release", "8", "-encoding", "UTF-8", "-nowarn", "-d", str(classes), "-cp", cp, *java_files],
                       check=True)
        OUT.mkdir(parents=True, exist_ok=True)
        for old in OUT.glob("*.jar"):
            old.unlink()
        # jar = zip + 매니페스트
        with zipfile.ZipFile(OUT / "hwp2hwpx-miniheaven.jar", "w", zipfile.ZIP_DEFLATED) as zf:
            zf.writestr("META-INF/MANIFEST.MF", "Manifest-Version: 1.0\r\nCreated-By: mini-heaven\r\n\r\n")
            for f in sorted(classes.rglob("*.class")):
                zf.write(f, f.relative_to(classes).as_posix())
        for lib in libs:
            shutil.copy2(lib, OUT / lib.name)
        shutil.copy2(top / "LICENSE" if (top / "LICENSE").exists() else next(top.glob("LICENSE*")), OUT / "LICENSE-hwp2hwpx.txt")
    (OUT / "README.md").write_text(
        "# hwp2hwpx (vendor)\n\n"
        "scripts/build_hwp2hwpx.py 로 만든 파일. 다시 만들 때만 실행한다.\n\n"
        f"- hwp2hwpx: https://github.com/neolord0/hwp2hwpx 커밋 {HWP2HWPX_COMMIT} (Apache-2.0)\n"
        + "".join(f"- {n} {v}: Maven Central kr.dogfoot (Apache-2.0)\n" for n, v in LIBS.items())
        + "- MiniHeavenHwp: 앱이 부르는 진입점(scripts/build_hwp2hwpx.py 안의 소스)\n",
        encoding="utf-8",
    )
    print("완료:", sorted(p.name for p in OUT.iterdir()))


if __name__ == "__main__":
    sys.exit(main())
