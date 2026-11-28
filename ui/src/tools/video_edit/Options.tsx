// 영상 편집: 위에 구간 자르기(자르기 도구의 타임라인 그대로), 아래에 화면·속도·소리·저장을 묶어서 보여 준다.
// 음원을 넣으면 화면 묶음과 용량 맞추기(video_only)는 숨긴다.
import { useMemo } from "react";
import { t } from "../../i18n";
import { OptionsForm } from "../../shell/OptionsForm";
import type { ToolOptionsProps } from "../index";
import { TrimOptions } from "../media_trim/Options";

const SECTIONS = ["screen", "timing", "sound", "save"] as const;

export function VideoEditOptions(props: ToolOptionsProps) {
  const { tool, inputs, values, onChange, disabled } = props;
  const file = inputs[0];
  const isVideo = !file || file.mime.startsWith("video/");
  const trimTool = useMemo(
    () => ({
      ...tool,
      options: tool.options.filter((o) => o.type === "segments"),
    }),
    [tool],
  );
  const titles: Record<(typeof SECTIONS)[number], string> = {
    screen: t("edit.section.screen"),
    timing: t("edit.section.timing"),
    sound: t("edit.section.sound"),
    save: t("edit.section.save"),
  };

  return (
    <div className="video-edit">
      <section className="edit-section" data-testid="edit-section-trim">
        <h3 className="edit-section-title">{t("edit.section.trim")}</h3>
        <TrimOptions {...props} tool={trimTool} />
      </section>
      {SECTIONS.map((sec) => {
        const opts = tool.options.filter(
          (o) => o.section === sec && (isVideo || !o.video_only),
        );
        if (!opts.length) return null;
        return (
          <section
            key={sec}
            className="edit-section"
            data-testid={`edit-section-${sec}`}
          >
            <h3 className="edit-section-title">{titles[sec]}</h3>
            <OptionsForm
              options={opts}
              values={values}
              onChange={onChange}
              disabled={disabled}
            />
          </section>
        );
      })}
      <p className="muted small-hint">{t("edit.oneEncode")}</p>
    </div>
  );
}
