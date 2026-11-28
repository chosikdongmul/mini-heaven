"""neospike-ko-gec 의 check.py(교정 탐색 코드)를 앱에 들여오기 — PyTorch 쓰는 부분만 바꾼다.

    python scripts/vendor_neospike.py <check.py 경로>   →  app/core/spellfix/neospike.py

바꾸는 것(나머지 후보 만들기·빔·되돌림 규칙은 원본 그대로):
- 모델 정의·체크포인트 읽기·fla 커널(PyTorch) → 뺌. 모델은 app/core/spellfix/model.py(onnxruntime)가 맡는다.
- Graphs·Scorer·LocalScorer(CUDA 그래프·국소 채점) → onnxruntime 으로 채우는 Scorer 하나. 국소 채점은 끈다(TUNE.local_min = 0).
- _LMCache(놀람 계산)·make_checker → 같은 계산을 numpy 로.
원본: https://huggingface.co/skywood/neospike-ko-gec (Apache-2.0, Copyright Daniel-Heo)
"""

from __future__ import annotations

import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "app" / "core" / "spellfix" / "neospike.py"

HEADER = '''# ruff: noqa
# 이 파일은 scripts/vendor_neospike.py 가 원본 check.py 에서 만든다. 직접 고치지 말 것.
# 원본: skywood/neospike-ko-gec check.py — Apache License 2.0, Copyright Daniel-Heo (vendor/spellfix/LICENSE·NOTICE)
# 바꾼 것: PyTorch 모델·CUDA 그래프·국소 채점을 빼고, 채점(Scorer)·놀람 계산(_LMCache)·make_checker 를 onnxruntime/numpy 로 바꿈.
'''

SCORER = '''
class Scorer:
    """(바꾼 부분) onnxruntime 으로 채점한다. score(요청들): 모든 행을 길이 순으로 묶어 한 번씩 순전파하고
    행마다 비트 합(bits)·위치별 비트(pb)·앞 n_lp 행의 log2 확률(lp, fp16)·keep 이면 확률 보관(kept)을 채운다."""

    CELLS = 2048  # 한 번 순전파의 (행 수 × 길이) 상한

    def __init__(self, ckpt, device=None):
        from .model import StepLM

        self.lm = StepLM(ckpt)
        self.dev = types.SimpleNamespace(type="cpu")
        self.use_graph = False
        self.gr = None
        self.pb_sink = None

    def score(self, reqs):
        rows = [(q, i, s.encode("utf-8")) for q in reqs for i, s in enumerate(q.send)]
        rows.sort(key=lambda r: len(r[2]))
        k = 0
        while k < len(rows):
            T = max(1, len(rows[k][2]))
            n = max(1, self.CELLS // max(T, 64))
            part = rows[k:k + n]
            T = max(1, max(len(r[2]) for r in part))
            x = np.full((len(part), T), PAD_BYTE, dtype=np.int64)
            y = np.full((len(part), T), -1, dtype=np.int64)
            for r, (_, _, b) in enumerate(part):
                a = np.frombuffer(b, dtype=np.uint8)
                m = len(a)
                x[r, 0] = BOS_BYTE
                x[r, 1:m] = a[:m - 1]
                y[r, :m] = a
            lp = self.lm.log2_probs(x)
            pb = -np.take_along_axis(lp, np.maximum(y, 0)[..., None], -1)[..., 0]
            pb[y < 0] = 0.0
            for r, (q, i, b) in enumerate(part):
                m = len(b)
                q.bits[i] = float(pb[r, :m].sum(dtype=np.float32))
                q.pb[i] = pb[r, :m].astype(np.float32)
                if i < q.n_lp:
                    q.lp[i] = lp[r, :m].astype(np.float16)
                if q.keep:
                    q.kept[i] = (lp[r:r + 1].astype(np.float16), 0)
            k += len(part)

    def bits_lp(self, sents, n_lp, keep=False):
        q = _Req(list(sents), n_lp, keep)
        self.score([q])
        if self.pb_sink is not None:
            self.pb_sink.extend(q.pb)
        return q.bits, q.lp, q.kept or []


TUNE.local_min = 0      # 국소 채점(LocalScorer) 안 씀: 긴 문장도 통째로 채점(결과는 같은 목적식)
TUNE.overlap = False


'''

LMCACHE_GET = '''    def get(self, text):
        if text in self.m:
            return self.m[text]
        b = text.encode("utf-8")
        nb = []
        if b:
            lp = self.sc.lm.log2_probs(np.array([[BOS_BYTE] + list(b)], dtype=np.int64))[0]
            nb = [-float(lp[i, c]) for i, c in enumerate(b)]
'''

MAKE_CHECKER = '''def make_checker(ckpt, device=None):
    return Decoder(Scorer(ckpt or DEC_CKPT, device))
'''


def cut(src: str, start: str, end: str, repl: str) -> str:
    a = src.index(start)
    b = src.index(end, a)
    return src[:a] + repl + src[b:]


def main() -> None:
    src = Path(sys.argv[1]).read_text(encoding="utf-8")
    src = src.replace("#!/usr/bin/env python3\n", "", 1)
    for line in ("import torch\n", "import torch.nn.functional as F\n", "from torch import nn\n"):
        src = src.replace(line, "", 1)
    src = src.replace("import time\n", "import time\nimport types\n", 1)
    # 모델 정의(PyTorch) ~ fla 커널까지 빼기: 'HERE = ' 다음 줄부터 'class Tune' 앞의 @dataclass 까지
    a = src.index("\n", src.index("HERE = ")) + 1
    b = src.index("@dataclass\nclass Tune")
    src = src[:a] + "\nBOS_BYTE = 10\nPAD_BYTE = 0\n\n\n" + src[b:]
    # Graphs·Scorer·LocalScorer → onnxruntime Scorer (_Req 는 그대로 둔다)
    req_a = src.index("class _Req:")
    req_b = src.index("\nclass Scorer:")
    req = src[req_a:req_b]
    src = cut(src, "def _pow2_down(n):", "@dataclass\nclass DecTune", req + "\n" + SCORER)
    # _LMCache.get: torch → numpy
    a = src.index("    @torch.no_grad()\n    def get(self, text):")
    b = src.index("        nll, o = [], 0", a)
    src = src[:a] + LMCACHE_GET + src[b:]
    src = cut(src, "def make_checker(ckpt, device):", "\ndef _split_cuts", MAKE_CHECKER + "\n")
    code = re.compile(r"^[^#\"']*\btorch\b")  # 주석·문자열 앞에 나오는 torch 만(설명 글은 괜찮음)
    bad = [ln for ln in src.splitlines() if code.search(ln)]
    if bad:
        raise SystemExit("PyTorch 를 쓰는 줄이 남음:\n" + "\n".join(bad))
    OUT.write_text(HEADER + src, encoding="utf-8")
    print("완료:", OUT, f"{len(src.splitlines())}줄")


if __name__ == "__main__":
    main()
