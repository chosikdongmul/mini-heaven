"""보이스 모델(RVC) 목소리 바꾸기 — PyTorch 없이 onnxruntime + numpy 로.

흐름: 16kHz 소리 → ContentVec(HuBERT) 특징 768차원 → RMVPE 로 음높이 → RVC 합성기 → 모델 샘플레이트의 소리

- 합성기와 HuBERT 는 'ONNX 구조 틀'(vendor/rvc, scripts/build_rvc_templates.py 로 만듦)에 가중치를 채워 쓴다.
- 가중치 파일(.pth / pytorch_model.bin)은 PyTorch 형식(zip + pickle)이다. pickle 은 열 때 코드를 실행할 수 있어서,
  여기서는 텐서를 다시 만드는 데 필요한 이름만 허용하는 제한된 읽기(_SafeUnpickler)로 연다. 그 밖의 것이 나오면 거절한다.
- 공식 부품(engines 의 model_rvc): hubert_base(ContentVec, MIT), rmvpe.onnx(MIT) — lj1995/VoiceConversionWebUI.
"""

from __future__ import annotations

import collections
import io
import json
import os
import pickle
import threading
import zipfile
from dataclasses import dataclass
from pathlib import Path

import numpy as np

from . import engines, paths

TEMPLATES = paths.ROOT / "vendor" / "rvc"


class BadModel(ValueError):
    """보이스 모델을 읽을 수 없음(형식이 다르거나 지원하지 않는 구조). code: 화면에 보일 이유"""

    def __init__(self, code: str, detail: str = "") -> None:
        super().__init__(code)
        self.code = code
        self.detail = detail


# ---------- PyTorch 가중치 안전하게 읽기 ----------

_DTYPES = {
    "FloatStorage": np.float32, "HalfStorage": np.float16, "DoubleStorage": np.float64, "LongStorage": np.int64,
    "IntStorage": np.int32, "ShortStorage": np.int16, "CharStorage": np.int8, "ByteStorage": np.uint8,
    "BoolStorage": np.bool_, "BFloat16Storage": "bfloat16",
}


class _Storage:
    def __init__(self, name: str) -> None:
        self.name = name


def _rebuild_tensor(storage, offset, size, stride, *_rest):
    arr = storage
    if not size:
        return arr[offset:offset + 1].reshape(()).copy()
    item = arr.itemsize
    view = np.lib.stride_tricks.as_strided(arr[offset:], shape=tuple(size), strides=tuple(s * item for s in stride))
    return view.copy()


def _rebuild_parameter(data, *_rest):
    return data


class _SafeUnpickler(pickle.Unpickler):
    """텐서·사전·목록·숫자·글자만. 다른 클래스나 함수를 부르려 하면 거절한다."""

    ALLOWED = {
        ("collections", "OrderedDict"): collections.OrderedDict,
        ("torch._utils", "_rebuild_tensor_v2"): _rebuild_tensor,
        ("torch._utils", "_rebuild_parameter"): _rebuild_parameter,
    }

    def __init__(self, data: bytes, storages: dict) -> None:
        super().__init__(io.BytesIO(data))
        self._storages = storages

    def find_class(self, module, name):
        if (module, name) in self.ALLOWED:
            return self.ALLOWED[(module, name)]
        if module == "torch" and name in _DTYPES:
            return _Storage(name)
        raise pickle.UnpicklingError(f"허용하지 않는 항목: {module}.{name}")

    def persistent_load(self, pid):
        kind, storage_type, key, _location, _numel = pid[:5]
        if kind != "storage" or not isinstance(storage_type, _Storage):
            raise pickle.UnpicklingError("알 수 없는 저장 형식")
        return self._storages(key, storage_type.name)


def load_torch(source: str | os.PathLike | bytes) -> dict:
    """PyTorch zip 형식 파일 → 파이썬 값(텐서는 numpy)."""
    try:
        zf = zipfile.ZipFile(io.BytesIO(source) if isinstance(source, bytes) else source)
    except zipfile.BadZipFile as exc:
        raise BadModel("model_old_format") from exc
    with zf:
        names = zf.namelist()
        pkl = next((n for n in names if n.endswith("/data.pkl") or n == "data.pkl"), None)
        if pkl is None:
            raise BadModel("model_not_rvc")
        prefix = pkl[: -len("data.pkl")]
        cache: dict[str, np.ndarray] = {}

        def storage(key: str, type_name: str) -> np.ndarray:
            if key not in cache:
                raw = zf.read(f"{prefix}data/{key}")
                dt = _DTYPES[type_name]
                if dt == "bfloat16":
                    cache[key] = (np.frombuffer(raw, np.uint16).astype(np.uint32) << 16).view(np.float32)
                else:
                    cache[key] = np.frombuffer(raw, dt)
            return cache[key]

        try:
            return _SafeUnpickler(zf.read(pkl), storage).load()
        except (pickle.UnpicklingError, KeyError, ValueError, EOFError) as exc:
            raise BadModel("model_unsafe", str(exc)[:200]) from exc


# ---------- 틀 + 가중치 ----------

def _session(template: str, weights: dict[str, np.ndarray]):
    """틀(가중치 자리는 그래프 입력)에 가중치를 넣어 세션을 만든다. 가중치는 OrtValue 로 한 번만 만들어 둔다."""
    import onnxruntime as ort

    info = json.loads((TEMPLATES / f"{template}.json").read_text(encoding="utf-8"))
    opts = ort.SessionOptions()
    opts.intra_op_num_threads = max(1, (os.cpu_count() or 2) - 1)
    sess = ort.InferenceSession(str(TEMPLATES / f"{template}.onnx"), opts, providers=["CPUExecutionProvider"])
    feeds = {}
    for name, w in info["weights"].items():
        arr = weights.get(w["key"])
        if arr is None or list(arr.shape) != w["shape"]:
            raise BadModel("model_mismatch", f"{w['key']}: {None if arr is None else list(arr.shape)} != {w['shape']}")
        feeds[name] = ort.OrtValue.ortvalue_from_numpy(np.ascontiguousarray(arr.astype(w["dtype"])))
    return sess, feeds, info["meta"]


class _Net:
    def __init__(self, template: str, weights: dict[str, np.ndarray]) -> None:
        self.sess, self.weights, self.meta = _session(template, weights)

    def __call__(self, **inputs) -> np.ndarray:
        import onnxruntime as ort

        feeds = dict(self.weights)
        feeds.update({k: ort.OrtValue.ortvalue_from_numpy(np.ascontiguousarray(v)) for k, v in inputs.items()})
        return self.sess.run_with_ort_values(None, feeds)[0].numpy()


# ---------- 공식 부품(HuBERT, RMVPE) ----------

_parts: dict = {}
_lock = threading.Lock()


def _part(name: str):
    with _lock:
        if name not in _parts:
            folder = engines.require("model_rvc").parent
            if name == "hubert":
                raw = load_torch(folder / "hubert_base.bin")
                _parts[name] = _Net("hubert768", {k: v for k, v in raw.items()})
            else:
                import onnxruntime as ort

                opts = ort.SessionOptions()
                opts.intra_op_num_threads = max(1, (os.cpu_count() or 2) - 1)
                _parts[name] = ort.InferenceSession(str(folder / "rmvpe.onnx"), opts, providers=["CPUExecutionProvider"])
        return _parts[name]


def features(wave16k: np.ndarray) -> np.ndarray:
    """(표본,) 16kHz → (1, 프레임, 768). 프레임은 20ms(320표본)마다."""
    return _part("hubert")(audio=wave16k[None].astype(np.float32))


# --- RMVPE: 로그 멜 스펙트로그램(128칸, 30~8000Hz, 10ms) → 음높이 ---

def _mel_filters(sr=16000, n_fft=1024, n_mels=128, fmin=30.0, fmax=8000.0) -> np.ndarray:
    """librosa.filters.mel(htk=True, norm='slaney') 와 같은 삼각 필터"""
    def hz2mel(f):
        return 2595.0 * np.log10(1.0 + np.asarray(f) / 700.0)

    def mel2hz(m):
        return 700.0 * (10.0 ** (np.asarray(m) / 2595.0) - 1.0)

    fft_f = np.linspace(0, sr / 2, n_fft // 2 + 1)
    mel_f = mel2hz(np.linspace(hz2mel(fmin), hz2mel(fmax), n_mels + 2))
    fdiff = np.diff(mel_f)
    ramps = mel_f[:, None] - fft_f[None, :]
    lower = -ramps[:-2] / fdiff[:-1, None]
    upper = ramps[2:] / fdiff[1:, None]
    weights = np.maximum(0, np.minimum(lower, upper))
    weights *= (2.0 / (mel_f[2:n_mels + 2] - mel_f[:n_mels]))[:, None]
    return weights.astype(np.float32)


_MEL = None
_HANN1024 = (0.5 - 0.5 * np.cos(2 * np.pi * np.arange(1024) / 1024)).astype(np.float32)
_CENTS = 20 * np.arange(360) + 1997.3794084376191


def _log_mel(wave16k: np.ndarray) -> np.ndarray:
    global _MEL
    if _MEL is None:
        _MEL = _mel_filters()
    x = np.pad(wave16k.astype(np.float32), (512, 512), mode="reflect")
    frames = 1 + (len(x) - 1024) // 160
    idx = np.arange(1024)[None, :] + 160 * np.arange(frames)[:, None]
    mag = np.abs(np.fft.rfft(x[idx] * _HANN1024, axis=-1)).T  # (513, 프레임)
    return np.log(np.maximum(_MEL @ mag, 1e-5))


def pitch(wave16k: np.ndarray, threshold: float = 0.03) -> np.ndarray:
    """(표본,) 16kHz → 10ms 마다 음높이(Hz, 소리 없는 곳은 0)"""
    mel = _log_mel(wave16k)
    n = mel.shape[1]
    pad = 32 * ((n - 1) // 32 + 1) - n
    mel = np.pad(mel, ((0, 0), (0, pad)))[None].astype(np.float32)
    sal = _part("rmvpe").run(None, {"input": mel})[0][0, :n]  # (프레임, 360)
    center = np.argmax(sal, axis=1)
    sal_p = np.pad(sal, ((0, 0), (4, 4)))
    cents_p = np.pad(_CENTS, 4)
    idx = center[:, None] + np.arange(9)[None, :]
    w = np.take_along_axis(sal_p, idx, axis=1)
    c = (w * cents_p[idx]).sum(1) / np.maximum(w.sum(1), 1e-9)
    f0 = 10 * 2 ** (c / 1200)
    f0[sal.max(1) <= threshold] = 0
    return f0.astype(np.float32)


# ---------- 인덱스(학습한 목소리의 발음 특징 묶음) ----------

def read_faiss_ivfflat(path: str | os.PathLike) -> np.ndarray:
    """RVC 가 만든 .index(faiss IndexIVFFlat)에서 특징 벡터를 모두 꺼낸다 → (개수, 차원) float32.

    faiss 라이브러리 없이 파일 형식을 직접 읽는다: 머리('IwFl') → 거친 분류기(IndexFlat) → 직접 지도 → 'ilar' 목록들.
    목록마다 벡터가 float32 그대로 들어 있다. 형식이 다르면 BadModel("index_unsupported")."""
    import struct

    data = Path(path).read_bytes()
    pos = 0

    def take(fmt: str):
        nonlocal pos
        vals = struct.unpack_from("<" + fmt, data, pos)
        pos += struct.calcsize("<" + fmt)
        return vals if len(vals) > 1 else vals[0]

    def fourcc() -> bytes:
        nonlocal pos
        pos += 4
        return data[pos - 4:pos]

    def header() -> tuple[int, int, int]:
        d, ntotal = take("iq")
        take("qq")  # 쓰지 않는 칸 두 개
        take("B")  # is_trained
        metric = take("i")
        if metric > 1:
            take("f")
        return d, ntotal, metric

    try:
        if fourcc() != b"IwFl":
            raise BadModel("index_unsupported", "IVFFlat 이 아님")
        d, ntotal, _metric = header()
        nlist, _nprobe = take("QQ")
        q = fourcc()
        if q not in (b"IxF2", b"IxFI"):
            raise BadModel("index_unsupported", f"분류기 {q!r}")
        header()
        n_floats = take("Q")
        pos += n_floats * 4
        dm_type = take("B")
        n_dm = take("Q")
        pos += n_dm * 8
        if dm_type == 2:  # 해시 표 직접 지도
            n_hash = take("Q")
            pos += n_hash * 16
        if fourcc() != b"ilar":
            raise BadModel("index_unsupported", "목록 형식")
        nl, code_size = take("QQ")
        if nl != nlist or code_size != d * 4:
            raise BadModel("index_unsupported", "목록 크기")
        kind = fourcc()
        n = take("Q")
        raw = struct.unpack_from(f"<{n}Q", data, pos)
        pos += n * 8
        if kind == b"full":
            sizes = list(raw)
        elif kind == b"sprs":
            sizes = [0] * nlist
            for i in range(0, n, 2):
                sizes[raw[i]] = raw[i + 1]
        else:
            raise BadModel("index_unsupported", f"목록 종류 {kind!r}")
        chunks = []
        for size in sizes:
            if size:
                chunks.append(np.frombuffer(data, np.float32, size * d, pos).reshape(size, d))
                pos += size * code_size + size * 8  # 벡터들, 그다음 번호(id)들
        vecs = np.concatenate(chunks) if chunks else np.zeros((0, d), np.float32)
    except (struct.error, ValueError) as exc:
        raise BadModel("index_unsupported", str(exc)[:200]) from exc
    if len(vecs) != ntotal:
        raise BadModel("index_unsupported", f"벡터 수 {len(vecs)} != {ntotal}")
    return np.ascontiguousarray(vecs, np.float32)


def retrieve(feats: np.ndarray, bank: np.ndarray, k: int = 8) -> np.ndarray:
    """(프레임, 차원) 특징마다 묶음에서 가장 가까운 k개를 거리² 의 역수² 로 섞은 것(RVC 와 같은 방식, 정확한 최근접)."""
    out = np.empty_like(feats)
    bank_sq = np.einsum("ij,ij->i", bank, bank)
    for s in range(0, len(feats), 512):  # 메모리를 아끼려고 512프레임씩
        q = feats[s:s + 512]
        dist = np.maximum((q * q).sum(1)[:, None] + bank_sq[None, :] - 2.0 * (q @ bank.T), 1e-6)
        idx = np.argpartition(dist, k, axis=1)[:, :k]
        d = np.take_along_axis(dist, idx, axis=1)
        w = np.square(1.0 / d)
        w /= w.sum(1, keepdims=True)
        out[s:s + 512] = np.einsum("tk,tkd->td", w, bank[idx])
    return out


# ---------- 사용자 보이스 모델 ----------

@dataclass
class VoiceModel:
    path: Path
    name: str
    sr: int
    version: str
    net: _Net


_models: dict[str, VoiceModel] = {}
_banks: dict[str, np.ndarray] = {}


def load_bank(path: str | os.PathLike) -> np.ndarray:
    """보관함에 저장해 둔 인덱스 벡터(.npy, float16) → float32. 한 번 읽으면 기억한다."""
    p = Path(path)
    key = f"{p.resolve()}|{p.stat().st_mtime_ns}"
    with _lock:
        if key not in _banks:
            _banks[key] = np.load(p, allow_pickle=False).astype(np.float32)
        return _banks[key]


def load_model(path: str | os.PathLike) -> VoiceModel:
    p = Path(path)
    key = f"{p.resolve()}|{p.stat().st_mtime_ns}"
    with _lock:
        if key in _models:
            return _models[key]
    cpt = load_torch(p)
    if not isinstance(cpt, dict) or "weight" not in cpt or "config" not in cpt:
        raise BadModel("model_not_rvc")
    version, sr, f0 = str(cpt.get("version", "v1")), str(cpt.get("sr", "")), int(cpt.get("f0", 1))
    sr_num = {"32k": 32000, "40k": 40000, "48k": 48000}.get(sr, int(sr) if sr.isdigit() else 0)
    template = f"rvc_{version}_{sr_num}_f0"
    if f0 != 1 or not (TEMPLATES / f"{template}.onnx").is_file():
        raise BadModel("model_unsupported", f"{version} {sr} f0={f0}")
    weights = {k: np.asarray(v, dtype=np.float32) for k, v in cpt["weight"].items()}
    net = _Net(template, weights)
    model = VoiceModel(p, p.stem, sr_num, version, net)
    with _lock:
        _models[key] = model
    return model


F0_MEL_MIN = 1127 * np.log(1 + 50 / 700)
F0_MEL_MAX = 1127 * np.log(1 + 1100 / 700)


PROTECT = 0.33  # 무성음(자음·숨소리)은 원래 특징을 이만큼 지켜 뭉개지지 않게(RVC 기본값)


def convert(wave16k: np.ndarray, model: VoiceModel, semitones: float = 0.0, seed: int = 0,
            bank: np.ndarray | None = None, index_rate: float = 0.0) -> np.ndarray:
    """16kHz 소리(목소리 하나) → 모델 목소리(model.sr). 앞뒤에 0.3초 거울 패딩을 붙였다 떼어 가장자리 잡음을 줄인다.

    bank·index_rate: 모델의 인덱스(학습한 목소리의 발음 특징)를 이만큼 섞어 발음·음색을 원래 목소리에 더 가깝게(RVC 와 같은 방식)."""
    pad = 4800
    x = np.pad(wave16k.astype(np.float32), (pad, pad), mode="reflect")
    feats = features(x)
    feats0 = feats
    used_index = bank is not None and len(bank) > 0 and index_rate > 0
    if used_index:
        found = retrieve(feats[0], bank)[None]
        feats = (found * index_rate + feats[0][None] * (1 - index_rate)).astype(np.float32)
    feats = np.repeat(feats, 2, axis=1)  # 20ms → 10ms(음높이와 맞춤)
    feats0 = np.repeat(feats0, 2, axis=1)
    f0 = pitch(x) * (2 ** (semitones / 12))
    n = min(feats.shape[1], len(f0))
    feats, feats0, f0 = feats[:, :n], feats0[:, :n], f0[:n]
    if used_index:
        keep = np.where(f0 > 0, 1.0, PROTECT).astype(np.float32)[None, :, None]  # 유성음은 섞은 것, 무성음은 원래 쪽으로
        feats = feats * keep + feats0 * (1 - keep)
    mel = 1127 * np.log(1 + f0 / 700)
    coarse = np.where(mel > 0, (mel - F0_MEL_MIN) * 254 / (F0_MEL_MAX - F0_MEL_MIN) + 1, 1)
    coarse = np.clip(np.rint(coarse), 1, 255).astype(np.int64)
    rng = np.random.default_rng(seed)
    out = model.net(
        phone=feats.astype(np.float32), phone_lengths=np.array([n], np.int64), pitch=coarse[None],
        pitchf=f0[None].astype(np.float32), ds=np.array([0], np.int64),
        rnd=(rng.standard_normal((1, 192, n)) * 0.66666).astype(np.float32),
    ).reshape(-1)
    cut = int(pad * model.sr / 16000)
    return out[cut:len(out) - cut]
