"""맞춤법 교정 모델(neospike-ko-gec)용 ONNX '구조 틀' 만들기 — 개발 PC에서 한 번만, PyTorch 가 있는 따로 된 환경에서 돌린다.

앱은 PyTorch 없이 돌아야 하므로:
1) 여기서 모델 '한 걸음'(64바이트 조각 하나 + 앞 조각에서 넘어온 상태)을 ONNX로 내보낸 뒤 가중치를 모두 빼고,
   각 가중치가 원래 safetensors 의 어느 이름인지 적은 작은 틀(vendor/spellfix/neospike_step{16,32,64}.onnx + neospike_step.json)을 만든다.
2) 앱은 처음 쓸 때 공식 가중치(Apache-2.0, 커밋 고정·SHA-256 확인)를 받아 틀에 채우고, 조각마다 상태를 넘기며 돌린다
   (app/core/spellfix/model.py). 문장 길이와 상관없이 틀 하나로 된다.

한 조각 안의 delta rule 은 원본(check.py chunk_gated_delta_rule)과 같은 식인데, ONNX 에 없는 삼각 풀이 대신
대각 블록을 키워 가며 합치는 역행렬(tri_inv)을 쓴다(앞에서부터 차례로 푸는 것과 같은 결과).

    <PyTorch 환경 python> scripts/build_spellfix_template.py <neospike 폴더(check.py 와 safetensors 가 든 곳)>

채운 틀의 출력이 원본 PyTorch 모델과 같은지(여러 조각에 걸친 긴 문장 포함) 확인하고, 다르면 실패한다.
"""

from __future__ import annotations

import hashlib
import json
import math
import sys
from pathlib import Path

import numpy as np
import onnx
import onnxruntime as ort
import torch
import torch.nn.functional as F
from onnx import numpy_helper
from torch import nn

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "vendor" / "spellfix"
CHUNKS = (16, 32, 64)  # 틀마다 조각 길이(고정). 남은 길이에 맞는 가장 작은 틀을 써서 덧붙임 낭비를 줄인다


def plan_chunks(T: int) -> list[int]:
    """길이 T 를 조각 길이 목록으로: 64 씩, 남은 것은 16·32·32+16·64 중 가장 작게(앱도 같은 규칙)"""
    out = [64] * (T // 64)
    r = T % 64
    out += [] if r == 0 else [16] if r <= 16 else [32] if r <= 32 else [32, 16] if r <= 48 else [64]
    return out
LN2 = math.log(2.0)


def _digest(a: np.ndarray) -> str:
    a = np.ascontiguousarray(a)
    return hashlib.sha1(a.tobytes() + str(a.shape).encode() + str(a.dtype).encode()).hexdigest()


class Step(nn.Module):
    """조각 하나(C 바이트) 순전파. 상태: delta rule S (B, L, H, dk, dv), 컨볼루션 앞 입력 (B, L, k−1, D)"""

    def __init__(self, state: dict[str, torch.Tensor], cfg: dict, C: int) -> None:
        super().__init__()
        self.D, self.H, self.L = cfg["d_model"], cfg["n_head"], cfg["n_layer"]
        self.dh, self.k = self.D // self.H, cfg["conv_kernel"]
        self.topk = max(1, int(cfg["ffn_mult"] * self.D * cfg["topk_ratio"]))
        # 가중치는 원래 값 그대로(전치·합치기 없이) 등록해야 틀에서 원래 이름으로 찾을 수 있다
        self.w = nn.ParameterDict({k.replace(".", "__"): nn.Parameter(v.float(), requires_grad=False)
                                   for k, v in state.items() if v.is_floating_point()})
        incl = torch.ones(C, C).tril()
        self.register_buffer("incl", incl)
        self.register_buffer("strict", incl.tril(-1))
        self.register_buffer("eye", torch.eye(C))

    def p(self, name: str) -> torch.Tensor:
        return self.w[name.replace(".", "__")]

    @staticmethod
    def rms(x, w, eps=1e-6):
        return x * torch.rsqrt(x.pow(2).mean(-1, keepdim=True) + eps) * w

    def favor(self, x, i):
        s = self.p(f"blocks.{i}.attn.log_scale").exp().view(1, -1, 1, 1)
        x = F.normalize(x, dim=-1) * s
        proj = torch.einsum("bhtd,hmd->bhtm", x, self.p(f"blocks.{i}.attn.omega"))
        return torch.exp(proj - 0.5 * torch.logsumexp(2 * proj, -1, keepdim=True))

    @staticmethod
    def tri_inv(L):
        """단위 하삼각 L (B,H,C,C) 의 역행렬. 대각 블록을 1→2→4→…→C 로 키우며
        [[X11, 0], [−X22·L21·X11, X22]] 로 합친다(앞에서부터 차례로 푸는 것과 같은 안정성, 층마다 한 번에)."""
        B, H, C = L.shape[0], L.shape[1], L.shape[-1]
        X = torch.ones_like(L[..., :1, :1]).reshape(B, H, 1, 1, 1).expand(B, H, C, 1, 1)
        s = 1
        while s < C:
            m = C // (2 * s)
            L6 = L.reshape(B, H, m, 2 * s, m, 2 * s)
            Ld = torch.einsum("bhiajc,ij->bhiac", L6, torch.eye(m, dtype=L.dtype))   # 대각 블록만
            X = X.reshape(B, H, m, 2, s, s)
            X11, X22 = X[:, :, :, 0], X[:, :, :, 1]
            X21 = -(X22 @ Ld[..., s:, :s] @ X11)
            top = torch.cat([X11, torch.zeros_like(X11)], -1)
            bot = torch.cat([X21, X22], -1)
            X = torch.cat([top, bot], -2)
            s *= 2
        return X.reshape(B, H, C, C)

    def delta(self, q, k, v, log_a, beta, S0):
        G = log_a.cumsum(-1)                                            # (B,H,C)
        diff = G[..., :, None] - G[..., None, :]
        decay = torch.exp(torch.clamp(diff, max=0.0)) * self.incl       # s≤t 만
        A = beta[..., :, None] * decay * (k @ k.transpose(-1, -2)) * self.strict
        inv = self.tri_inv(self.eye + A)
        rhs = torch.cat([beta[..., None] * v, (beta * G.exp())[..., None] * k], -1)
        sol = inv @ rhs
        dv = v.shape[-1]
        U_bar, W = sol[..., :dv], sol[..., dv:]
        P = (q @ k.transpose(-1, -2)) * decay
        q_g = q * G.exp()[..., None]
        k_d = k * (G[..., -1:] - G).exp()[..., None]
        g_C = G[..., -1].exp()
        U = U_bar - W @ S0
        o = q_g @ S0 + P @ U
        S1 = g_C[..., None, None] * S0 + k_d.transpose(-1, -2) @ U
        return o, S1

    def forward(self, idx, S, conv):
        B, T = idx.shape
        D, H, dh, k = self.D, self.H, self.dh, self.k
        emb = self.p("emb.weight")
        x = emb[idx]
        S_out, conv_out = [], []
        for i in range(self.L):
            pre = f"blocks.{i}."
            a = self.rms(x, self.p(pre + "n1.weight"))
            ap = torch.cat([conv[:, i], a], 1)
            conv_out.append(ap[:, -(k - 1):])
            cw = self.p(pre + "attn.conv.conv.weight")                  # (D,1,k)
            u = self.p(pre + "attn.conv.conv.bias")
            for j in range(k):
                u = u + ap[:, j:j + T] * cw[:, 0, j]
            q, kk, v = F.linear(u, self.p(pre + "attn.qkv.weight")).split(D, -1)
            q, kk, v = (t.reshape(B, T, H, dh).transpose(1, 2) for t in (q, kk, v))
            q, kk = self.favor(q, i), self.favor(kk, i)
            z = F.linear(a, self.p(pre + "attn.ab.weight"), self.p(pre + "attn.ab.bias"))
            dl = F.softplus(z)
            log_a = (-dl * self.p(pre + "attn.A_log").exp()).transpose(1, 2)
            beta = (1 - torch.exp(-dl)).transpose(1, 2)
            o, S1 = self.delta(q, kk, v, log_a, beta, S[:, i])
            S_out.append(S1)
            o = self.rms(o, self.p(pre + "attn.onorm.weight")).transpose(1, 2).reshape(B, T, D)
            g = F.silu(F.linear(a, self.p(pre + "attn.gate.weight")))
            x = x + F.linear(o * g, self.p(pre + "attn.out.weight"))
            f = self.rms(x, self.p(pre + "n2.weight"))
            h = F.relu(F.linear(f, self.p(pre + "ffn.up.weight"), self.p(pre + "ffn.up.bias")))
            kth = torch.topk(h, self.topk, dim=-1).values[..., -1:]
            h = torch.where(h >= kth, h, torch.zeros_like(h))
            x = x + F.linear(h, self.p(pre + "ffn.down.weight"))
        logits = F.linear(self.rms(x, self.p("norm.weight")), emb)
        return torch.log_softmax(logits, -1) / LN2, torch.stack(S_out, 1), torch.stack(conv_out, 1)


def strip(path: Path, state: dict[str, np.ndarray]) -> dict:
    """ONNX 에서 원래 가중치와 값이 같은 것을 빼 그래프 입력으로 바꾸고, 원래 이름 표를 만든다."""
    m = onnx.load(str(path))
    by_hash = {}
    for k, v in state.items():
        by_hash.setdefault(_digest(v), k)
    mapping, keep, kept_bytes = {}, [], 0
    for init in m.graph.initializer:
        arr = numpy_helper.to_array(init)
        key = by_hash.get(_digest(arr))
        if key is not None and arr.size >= 8:
            mapping[init.name] = {"key": key, "shape": list(arr.shape), "dtype": str(arr.dtype)}
            m.graph.input.append(onnx.helper.make_tensor_value_info(init.name, init.data_type, list(arr.shape)))
        else:
            keep.append(init)
            kept_bytes += arr.nbytes
    del m.graph.initializer[:]
    m.graph.initializer.extend(keep)
    onnx.save(m, str(path))
    print(f"틀: 가중치 {len(mapping)}개 뺌, 남은 상수 {kept_bytes / 1024:.0f}KB, 파일 {path.stat().st_size / 1024:.0f}KB")
    return mapping


def main() -> None:
    src = Path(sys.argv[1])
    sys.path.insert(0, str(src))
    import check  # 원본 추론 코드(확인용)

    ckpt = src / "neospike-ko-gec-f16.safetensors"
    ref_model = check.load_ckpt(str(ckpt), "cpu")
    ck, cfg = check._read_ckpt(str(ckpt), "cpu")
    state = {k: v for k, v in ck["model"].items() if k != "head.weight"}          # head = emb (공유)
    L, H, dk, D, k = cfg.n_layer, cfg.n_head, cfg.n_features, cfg.d_model, cfg.conv_kernel
    dv = D // H
    OUT.mkdir(parents=True, exist_ok=True)
    np_state = {k2: v.float().numpy() for k2, v in state.items() if v.is_floating_point()}
    mapping = None
    for C in CHUNKS:
        step = Step(state, vars(cfg), C).eval()
        onnx_path = OUT / f"neospike_step{C}.onnx"
        B = 2
        args = (torch.zeros(B, C, dtype=torch.long), torch.zeros(B, L, H, dk, dv), torch.zeros(B, L, k - 1, D))
        with torch.no_grad():
            torch.onnx.export(step, args, str(onnx_path), input_names=["idx", "state", "conv"],
                              output_names=["logp2", "state_out", "conv_out"], opset_version=17, dynamo=False,
                              do_constant_folding=False,
                              dynamic_axes={n: {0: "b"} for n in ("idx", "state", "conv", "logp2", "state_out", "conv_out")})
        m = strip(onnx_path, np_state)
        if mapping is not None and m != mapping:
            raise SystemExit("틀마다 가중치 이름이 다름")
        mapping = m
    meta = {"source": "skywood/neospike-ko-gec", "file": ckpt.name, "chunks": list(CHUNKS),
            "layers": L, "heads": H, "dk": dk, "dv": dv, "d_model": D, "conv": k - 1, "weights": mapping}
    (OUT / "neospike_step.json").write_text(json.dumps(meta, ensure_ascii=False, indent=1), encoding="utf-8")

    # 확인: 틀 + 가중치 → 조각마다 상태를 넘기며 → 원본 전체 순전파와 같은가
    sessions = {C: ort.InferenceSession(str(OUT / f"neospike_step{C}.onnx"), providers=["CPUExecutionProvider"]) for C in CHUNKS}
    feeds_w = {name: np_state[w["key"]].astype(np.float32) for name, w in mapping.items()}
    rng = np.random.RandomState(7)
    worst = 0.0
    for b, T in ((1, 20), (3, 64), (2, 40), (4, 150), (2, 300)):
        x = rng.randint(1, 256, size=(b, T)).astype(np.int64)
        x[:, 0] = 10
        with torch.no_grad():
            ref = torch.log_softmax(ref_model(torch.from_numpy(x))[0], -1).numpy() / LN2
        sizes = plan_chunks(T)
        xp = np.pad(x, ((0, 0), (0, sum(sizes) - T)))
        S = np.zeros((b, L, H, dk, dv), np.float32)
        cv = np.zeros((b, L, k - 1, D), np.float32)
        outs, c = [], 0
        for C in sizes:
            lp, S, cv = sessions[C].run(None, {"idx": xp[:, c:c + C], "state": S, "conv": cv, **feeds_w})
            outs.append(lp)
            c += C
        got = np.concatenate(outs, 1)[:, :T]
        d = float(np.abs(got - ref).max())
        worst = max(worst, d)
        print(f"B={b} T={T} 조각 {sizes}: 원본과 최대 차이 {d:.2e} (log2 확률)")
    if worst > 2e-3:
        raise SystemExit(f"원본과 다름: {worst}")
    print("완료:", OUT)


if __name__ == "__main__":
    main()
