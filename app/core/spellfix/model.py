"""neospike-ko-gec 바이트 언어 모델을 PyTorch 없이 돌린다(onnxruntime, CPU).

원본: https://huggingface.co/skywood/neospike-ko-gec (Apache-2.0, Copyright Daniel-Heo).
- 구조 틀 vendor/spellfix/neospike_step{16,32,64}.onnx(가중치 없음, scripts/build_spellfix_template.py 로 만듦)에
  공식 safetensors 가중치를 채워 쓴다(가중치는 세 틀이 함께 씀).
- 틀은 조각 하나(16·32·64바이트)를 계산하고 상태(delta rule S, 컨볼루션 앞 입력)를 넘긴다. 긴 문장은 조각을 이어 돌리고,
  끝에 남은 길이는 가장 작은 틀로(덧붙임 계산을 줄임). 결과는 원본 PyTorch 모델과 같다(차이 1e-4 이하).
"""

from __future__ import annotations

import json
import os
import struct
import threading
from pathlib import Path

import numpy as np

from .. import paths

FOLDER = paths.ROOT / "vendor" / "spellfix"
BOS_BYTE = 10
PAD_BYTE = 0
_DT = {"F16": np.float16, "F32": np.float32, "I64": np.int64}


def read_safetensors(path: str | Path) -> tuple[dict[str, np.ndarray], dict[str, str]]:
    """safetensors 파일을 numpy로(라이브러리 없이: 8바이트 머리 길이 + JSON 머리 + 원자료). 가중치만 들어 있는 안전한 형식."""
    data = Path(path).read_bytes()
    n = struct.unpack("<Q", data[:8])[0]
    head = json.loads(data[8:8 + n])
    meta = head.pop("__metadata__", {}) or {}
    base = 8 + n
    out = {}
    for name, info in head.items():
        dt = np.dtype(_DT[info["dtype"]])
        a, b = info["data_offsets"]
        arr = np.frombuffer(data, dtype=dt, count=(b - a) // dt.itemsize, offset=base + a).reshape(info["shape"])
        out[name] = arr.astype(np.float32) if arr.dtype == np.float16 else arr.copy()
    return out, meta


def plan_chunks(T: int) -> list[int]:
    """길이 T 를 조각 길이 목록으로: 64 씩, 남은 것은 16·32·32+16·64 중 가장 작게"""
    out = [64] * (T // 64)
    r = T % 64
    out += [] if r == 0 else [16] if r <= 16 else [32] if r <= 32 else [32, 16] if r <= 48 else [64]
    return out


class StepLM:
    """log2_probs(바이트 (B,T)) → (B,T,256) 다음 바이트 log2 확률. 첫 칸은 BOS(\\n)."""

    def __init__(self, weights: str | Path) -> None:
        import onnxruntime as ort

        info = json.loads((FOLDER / "neospike_step.json").read_text(encoding="utf-8"))
        state, meta = read_safetensors(weights)
        if int(meta.get("version", 0)) != 4:
            raise ValueError("모르는 모델 판")
        self.L, self.H, self.dk, self.dv, self.D, self.conv = (info[k] for k in ("layers", "heads", "dk", "dv", "d_model", "conv"))
        opts = ort.SessionOptions()
        opts.intra_op_num_threads = max(1, (os.cpu_count() or 2) - 1)
        opts.add_session_config_entry("session.intra_op.allow_spinning", "0")  # 기다리는 동안 CPU를 잡아먹지 않게
        self.sessions = {C: ort.InferenceSession(str(FOLDER / f"neospike_step{C}.onnx"), opts, providers=["CPUExecutionProvider"])
                         for C in info["chunks"]}
        self.feeds = {name: ort.OrtValue.ortvalue_from_numpy(np.ascontiguousarray(state[w["key"]].astype(np.float32)))
                      for name, w in info["weights"].items()}
        self.lock = threading.Lock()

    def log2_probs(self, idx: np.ndarray) -> np.ndarray:
        B, T = idx.shape
        sizes = plan_chunks(T)
        x = np.pad(idx.astype(np.int64), ((0, 0), (0, sum(sizes) - T)), constant_values=PAD_BYTE)
        S = np.zeros((B, self.L, self.H, self.dk, self.dv), np.float32)
        cv = np.zeros((B, self.L, self.conv, self.D), np.float32)
        outs = []
        with self.lock:
            c = 0
            for C in sizes:
                lp, S, cv = self.sessions[C].run(None, {"idx": x[:, c:c + C], "state": S, "conv": cv, **self.feeds})
                outs.append(lp)
                c += C
        return np.concatenate(outs, 1)[:, :T]
