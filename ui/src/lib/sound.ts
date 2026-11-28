// 효과음: 파일 없이 짧은 음 두 개를 만든다. 설정에서 켰을 때만 울린다.
let ctx: AudioContext | null = null;

export function playSound(kind: "done" | "fail"): void {
  try {
    ctx ??= new AudioContext();
    const notes = kind === "done" ? [784, 1047] : [392, 330];
    notes.forEach((freq, i) => {
      const osc = ctx!.createOscillator();
      const gain = ctx!.createGain();
      const at = ctx!.currentTime + i * 0.12;
      osc.type = "sine";
      osc.frequency.value = freq;
      gain.gain.setValueAtTime(0.0001, at);
      gain.gain.exponentialRampToValueAtTime(0.12, at + 0.02);
      gain.gain.exponentialRampToValueAtTime(0.0001, at + 0.25);
      osc.connect(gain).connect(ctx!.destination);
      osc.start(at);
      osc.stop(at + 0.3);
    });
  } catch {
    // 소리를 못 내도 작업에는 상관없다
  }
}
