"""보이스 모델(RVC)용 ONNX '구조 틀' 만들기 — 개발 PC에서 한 번만, PyTorch 가 있는 따로 된 환경에서 돌린다.

앱은 PyTorch 없이 돌아야 하므로:
1) 여기서 모델을 ONNX로 내보낸 뒤 가중치를 모두 빼고, 각 가중치가 원래 파일의 어느 이름인지 적은
   작은 '틀'(vendor/rvc/*.onnx + *.json)을 만든다.
2) 앱은 처음 쓸 때 공식 가중치(MIT)나 사용자의 .pth 를 '가중치만 읽는' 제한된 방법으로 읽어 틀에 채운다(app/core/voice.py).

틀:
- hubert768: ContentVec(HuBERT base, lj1995/VoiceConversionWebUI hubert_base, MIT). 16kHz 소리 → 768차원 특징(마지막 층)
- rvc_v2_<sr>_f0: RVC v2 합성기(SynthesizerTrnMsNSFsidM, RVC 2.2.231006, MIT). 샘플레이트별

    python scripts/build_rvc_templates.py <RVC 코드 폴더> <hubert_base 폴더> [<보기용 .pth> ...]

가중치를 채운 결과가 PyTorch 출력과 같은지 확인하고, 다르면 실패한다.
"""

from __future__ import annotations

import hashlib
import json
import sys
from pathlib import Path

import numpy as np
import onnx
import onnxruntime as ort
import torch
from onnx import numpy_helper

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "vendor" / "rvc"


def _digest(a: np.ndarray) -> str:
    a = np.ascontiguousarray(a)
    return hashlib.sha1(a.tobytes() + str(a.shape).encode() + str(a.dtype).encode()).hexdigest()


def strip(model_path: Path, state: dict[str, np.ndarray], out_name: str, meta: dict) -> dict:
    """ONNX 에서 가중치를 빼고, 원래 이름 표를 만든다. 원래 가중치와 값이 같은 것만 뺀다(작은 상수는 틀에 남김)."""
    m = onnx.load(str(model_path))
    by_hash: dict[str, str] = {}
    for k, v in state.items():
        by_hash.setdefault(_digest(v), k)
    mapping, kept, removed_bytes = {}, 0, 0
    new_inits = []
    for init in m.graph.initializer:
        arr = numpy_helper.to_array(init)
        key = by_hash.get(_digest(arr))
        if key is not None and arr.size > 16:
            mapping[init.name] = {"key": key, "shape": list(arr.shape), "dtype": str(arr.dtype)}
            removed_bytes += arr.nbytes
            # 자리만 남긴다(입력으로 바꿔 채우기 쉽게): 크기 0 의 가짜 값 대신 그래프 입력으로 옮긴다
            m.graph.input.append(onnx.helper.make_tensor_value_info(init.name, init.data_type, list(arr.shape)))
        else:
            new_inits.append(init)
            kept += arr.nbytes
    del m.graph.initializer[:]
    m.graph.initializer.extend(new_inits)
    onnx.save(m, str(OUT / f"{out_name}.onnx"))
    info = {"meta": meta, "weights": mapping}
    (OUT / f"{out_name}.json").write_text(json.dumps(info, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"  {out_name}: 뺀 가중치 {len(mapping)}개 {removed_bytes / 1e6:.1f}MB, 틀에 남은 상수 {kept / 1e6:.2f}MB, "
          f"틀 파일 {(OUT / f'{out_name}.onnx').stat().st_size / 1e6:.2f}MB")
    return info


def fill_and_run(name: str, state: dict[str, np.ndarray], feeds: dict) -> np.ndarray:
    """앱이 하는 것과 같게: 틀 + 가중치로 돌려 본다."""
    info = json.loads((OUT / f"{name}.json").read_text(encoding="utf-8"))
    sess = ort.InferenceSession(str(OUT / f"{name}.onnx"), providers=["CPUExecutionProvider"])
    full = dict(feeds)
    for init_name, w in info["weights"].items():
        full[init_name] = state[w["key"]].astype(w["dtype"]).reshape(w["shape"])
    return sess.run(None, full)[0]


# ---------- HuBERT ----------

def build_hubert(hubert_dir: Path) -> None:
    from transformers import HubertConfig, HubertModel

    cfg = HubertConfig.from_pretrained(hubert_dir)
    model = HubertModel(cfg).eval()
    raw = torch.load(hubert_dir / "pytorch_model.bin", map_location="cpu", weights_only=True)
    missing, unexpected = model.load_state_dict({k.removeprefix("hubert."): v for k, v in raw.items()}, strict=False)
    print("  hubert 불러오기: 없는 키", missing, "남는 키", unexpected)
    audio = torch.randn(1, 16000 * 3)
    raw = {k: v.float() for k, v in raw.items()}  # 공식 파일은 16비트로 저장돼 있다. 비교는 32비트로
    tmp = OUT / "_hubert_full.onnx"
    torch.onnx.export(model, (audio,), str(tmp), input_names=["audio"], output_names=["feats"],
                      dynamic_axes={"audio": {1: "n"}, "feats": {1: "t"}}, opset_version=17,
                      do_constant_folding=False, dynamo=False)
    state = {k: v.numpy() for k, v in raw.items()}
    strip(tmp, state, "hubert768", {"source": "lj1995/VoiceConversionWebUI hubert_base (MIT)", "dim": 768})
    tmp.unlink()
    for n in (16000 * 3, 37011):  # 내보낸 길이와 다른 길이로도
        x = torch.randn(1, n)
        with torch.no_grad():
            ref = model(x).last_hidden_state.numpy()
        got = fill_and_run("hubert768", state, {"audio": x.numpy()})
        err = float(np.abs(ref - got).max())
        print(f"  hubert 확인(길이 {n}): 모양 {got.shape}, 최대 차이 {err:.2e}")
        assert ref.shape == got.shape and err < 1e-3, err


# ---------- RVC 합성기 ----------

def _patch_attention() -> None:
    """RVC 상대 위치 어텐션을 길이에 상관없이 내보내지게 바꾼다(계산 결과는 같음).

    원래 코드는 int(length), max(), if 로 덧댈 길이를 정해, 내보낼 때 그 길이가 상수로 굳어 버린다
    (다른 길이의 소리를 넣으면 Reshape 에서 실패). 같은 계산을 텐서 연산(자르기·붙이기·cumsum)만으로 한다."""
    import math

    import torch.nn.functional as F
    from infer.lib.infer_pack import attentions

    def rel_emb(self, emb, ones):
        w = self.window_size
        pos = torch.cat([ones, ones[1:]]).cumsum(0) - 1  # 0 .. 2l-2
        idx = pos - (ones.sum() - 1) + w  # 상대 위치 -(l-1)..(l-1) → 표의 줄
        valid = ((idx >= 0) & (idx <= 2 * w)).to(emb.dtype)
        return emb.index_select(1, idx.clamp(0, 2 * w).long()) * valid[None, :, None]

    def rel_to_abs(x):  # [b, h, l, 2l-1] → [b, h, l, l]
        b, h, l, _ = x.size()
        x = F.pad(x, [0, 1, 0, 0, 0, 0, 0, 0])
        flat = x.reshape(b, h, -1)
        flat = torch.cat([flat, flat[:, :, : l - 1] * 0], dim=2)
        return flat.view(b, h, l + 1, 2 * l - 1)[:, :, :l, l - 1:]

    def abs_to_rel(x):  # [b, h, l, l] → [b, h, l, 2l-1]
        b, h, l, _ = x.size()
        x = torch.cat([x, x[:, :, :, : l - 1] * 0], dim=3)
        flat = x.reshape(b, h, -1)
        flat = torch.cat([flat[:, :, :l] * 0, flat], dim=2)
        return flat.view(b, h, l, 2 * l)[:, :, :, 1:]

    def attention(self, query, key, value, mask=None):
        b, d, t_s = key.size()
        t_t = query.size(2)
        query = query.view(b, self.n_heads, self.k_channels, t_t).transpose(2, 3)
        key = key.view(b, self.n_heads, self.k_channels, t_s).transpose(2, 3)
        value = value.view(b, self.n_heads, self.k_channels, t_s).transpose(2, 3)
        q = query / math.sqrt(self.k_channels)
        scores = torch.matmul(q, key.transpose(-2, -1))
        ones = query[0, 0, :, 0] * 0 + 1  # 길이 l 의 1 (길이를 텐서로 들고 다니려고)
        if self.window_size is not None:
            scores = scores + rel_to_abs(self._matmul_with_relative_keys(q, rel_emb(self, self.emb_rel_k, ones)))
        if mask is not None:
            scores = scores.masked_fill(mask == 0, -1e4)
        p_attn = F.softmax(scores, dim=-1)
        output = torch.matmul(p_attn, value)
        if self.window_size is not None:
            output = output + self._matmul_with_relative_values(abs_to_rel(p_attn), rel_emb(self, self.emb_rel_v, ones))
        return output.transpose(2, 3).contiguous().view(b, d, t_t), p_attn

    attentions.MultiHeadAttention.attention = attention


def build_rvc(code_dir: Path, pth: Path) -> None:
    sys.path.insert(0, str(code_dir))
    from infer.lib.infer_pack import models_onnx
    from infer.lib.infer_pack.models_onnx import SynthesizerTrnMsNSFsidM

    # RVC 2.2.231006: modules.py 의 흐름 층(Flip 등)은 늘 (x, logdet) 둘을 돌려주는데, models_onnx.py 는 예전처럼 하나로 받는다.
    def _flow_forward(self, x, x_mask, g=None, reverse=False):
        for flow in (reversed(self.flows) if reverse else self.flows):
            out = flow(x, x_mask, g=g, reverse=reverse)
            x = out[0] if isinstance(out, tuple) else out
        return x

    models_onnx.ResidualCouplingBlock.forward = _flow_forward
    _patch_attention()

    cpt = torch.load(pth, map_location="cpu", weights_only=True)
    version, sr, f0 = cpt.get("version", "v1"), str(cpt["sr"]), int(cpt.get("f0", 1))
    assert version == "v2" and f0 == 1, (version, f0)
    cfg = list(cpt["config"])
    cfg[-3] = cpt["weight"]["emb_g.weight"].shape[0]
    net = SynthesizerTrnMsNSFsidM(*cfg, is_half=False, version=version).eval()
    net.load_state_dict(cpt["weight"], strict=False)
    t = 200
    args = (torch.rand(1, t, 768), torch.tensor([t]).long(), torch.randint(5, 255, (1, t)), torch.rand(1, t) * 300 + 100,
            torch.LongTensor([0]), torch.rand(1, 192, t))
    names = ["phone", "phone_lengths", "pitch", "pitchf", "ds", "rnd"]
    tmp = OUT / "_rvc_full.onnx"
    torch.onnx.export(net, args, str(tmp), input_names=names, output_names=["audio"],
                      dynamic_axes={"phone": [1], "pitch": [1], "pitchf": [1], "rnd": [2]}, opset_version=17,
                      do_constant_folding=False, dynamo=False)
    state = {k: v.float().numpy() for k, v in cpt["weight"].items()}
    name = f"rvc_v2_{sr}_f0"
    # 같은 구조인지 앱이 확인할 수 있게: 설정값(화자 수 제외)과 가중치 모양
    meta = {"source": "RVC 2.2.231006 SynthesizerTrnMsNSFsidM (MIT)", "version": version, "sr": int(sr), "f0": 1,
            "config": [c for i, c in enumerate(cfg) if i != len(cfg) - 3],
            "shapes": {k: list(v.shape) for k, v in state.items() if k != "emb_g.weight"}}
    strip(tmp, state, name, meta)
    tmp.unlink()
    for t2 in (t, 137):  # 내보낸 길이와 다른 길이로도
        a2 = (torch.rand(1, t2, 768), torch.tensor([t2]).long(), torch.randint(5, 255, (1, t2)), torch.rand(1, t2) * 300 + 100,
              torch.LongTensor([0]), torch.rand(1, 192, t2))
        # 합성기는 소리 바탕에 무작위 잡음(SineGen 의 randn)을 넣어 매번 조금씩 다르다.
        # 그래서 PyTorch 끼리 두 번 돌린 차이(잡음 바닥)와 견주고, 신호 대 차이 비(SNR)도 본다.
        with torch.no_grad():
            ref = net(*a2).numpy()
            ref2 = net(*a2).numpy()
        got = fill_and_run(name, state, {n: a.numpy() for n, a in zip(names, a2)})
        floor = float(np.abs(ref - ref2).max())
        err = float(np.abs(ref - got).max())
        snr = 10 * np.log10(np.sum(ref ** 2) / max(np.sum((ref - got) ** 2), 1e-12))
        print(f"  {name} 확인(길이 {t2}): 출력 {got.shape}, 최대 차이 {err:.2e} (PyTorch 끼리 {floor:.2e}), SNR {snr:.1f}dB")
        assert ref.shape == got.shape and err <= 3 * floor + 1e-3 and snr > 20, (err, floor, snr)


def main() -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    code_dir, hubert_dir = Path(sys.argv[1]), Path(sys.argv[2])
    print("HuBERT 틀")
    build_hubert(hubert_dir)
    for pth in sys.argv[3:]:
        print("RVC 틀:", Path(pth).name)
        build_rvc(code_dir, Path(pth))


if __name__ == "__main__":
    main()
