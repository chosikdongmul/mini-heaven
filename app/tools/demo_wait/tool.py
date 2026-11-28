"""시험 도구: 정해진 시간만큼 기다린 뒤 원본 옆에 `원본이름_시험.txt`를 만든다."""

from pathlib import Path

from app.core.jobs import ToolError

STEPS_PER_SECOND = 10


def run(ctx, inputs, options):
    seconds = float(options.get("seconds", 10))
    source = Path(inputs[0])
    out = ctx.new_output(source, ext=".txt")
    # 결과 파일을 처음부터 써 두면, 취소했을 때 반쯤 만든 파일이 정리되는지도 확인할 수 있다
    with open(out, "w", encoding="utf-8") as fh:
        fh.write(f"원본: {source.name}\n")
        steps = max(1, int(seconds * STEPS_PER_SECOND))
        for i in range(steps):
            ctx.sleep(1 / STEPS_PER_SECOND)
            left = round(seconds - (i + 1) / STEPS_PER_SECOND)
            ctx.progress((i + 1) / steps, "demo_waiting", left=left)
            if options.get("outcome") == "fail" and i + 1 >= steps // 2:
                raise ToolError("demo_failed")
        fh.write(f"{seconds:g}초 기다렸어요.\n")
