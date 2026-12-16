// 도구별 옵션 화면. 기본은 매니페스트 options 로 만든 공통 화면(OptionsForm)을 쓰고,
// 자르기처럼 미리보기·타임라인이 필요한 도구만 src/tools/<tool_id>/Options.tsx 를 만들어 여기에 등록한다.
import type { ComponentType } from "react";
import type { FileInfo, Job, Manifest } from "../types";
import { VolumeOptions } from "./audio_volume/Options";
import { RenameOptions } from "./file_rename/Options";
import { RenameResult } from "./file_rename/Result";
import { HwpOptions } from "./hwp_convert/Options";
import { HwpCompare } from "./hwp_convert/Result";
import { DownloadOptions } from "./media_download/Options";
import { PdfEditOptions } from "./pdf_edit/Options";
import { SignatureMaker } from "./pdf_sign/Maker";
import { SignPlacement } from "./pdf_sign/Options";
import { WatermarkOptions } from "./image_watermark/Options";
import { OrganizeOptions, OrganizeResult } from "./photo_organize/Options";
import { QrOptions } from "./qr_code/Options";
import { TextCountOptions } from "./text_count/Options";
import { UnitConvertOptions } from "./unit_convert/Options";
import { CalculatorOptions } from "./calculator/Options";
import { TextEncodingOptions } from "./text_encoding/Options";
import { FileDiffOptions } from "./file_diff/Options";
import { ProgramUninstallOptions } from "./program_uninstall/Options";
import { ScreenRecordOptions } from "./screen_record/Options";
import { TextSpeakOptions } from "./text_speak/Options";
import { SpellCheckOptions } from "./spell_check/Options";
import { SpeakerNames, SubtitleResult } from "./shared/SpeakerNames";
import { CaptureOptions } from "./screen_capture/Options";
import { TrimOptions } from "./media_trim/Options";
import { VideoEditOptions } from "./video_edit/Options";
import { MicRecorder } from "./transcribe/MicRecorder";

export interface ToolOptionsProps {
  tool: Manifest;
  inputs: FileInfo[];
  values: Record<string, unknown>;
  onChange: (key: string, value: unknown) => void;
  disabled: boolean;
}

export const toolOptionScreens: Record<string, ComponentType<ToolOptionsProps>> = {
  media_trim: TrimOptions,
  video_edit: VideoEditOptions,
  audio_volume: VolumeOptions,
  media_download: DownloadOptions,
  pdf_edit: PdfEditOptions,
  hwp_convert: HwpOptions,
  file_rename: RenameOptions,
  pdf_sign: SignPlacement,
  image_watermark: WatermarkOptions,
  screen_capture: CaptureOptions,
  photo_organize: OrganizeOptions,
  qr_code: QrOptions,
  text_count: TextCountOptions,
  unit_convert: UnitConvertOptions,
  calculator: CalculatorOptions,
  text_encoding: TextEncodingOptions,
  file_diff: FileDiffOptions,
  program_uninstall: ProgramUninstallOptions,
  screen_record: ScreenRecordOptions,
  text_speak: TextSpeakOptions,
  spell_check: SpellCheckOptions,
};

/** 파일 넣는 칸에 덧붙이는 것(예: 받아쓰기의 '녹음하고 받아쓰기'). job 은 이 도구가 파일 없이 시작한 작업(녹음) */
export interface InputExtraProps {
  tool: Manifest;
  job?: Job;
  values: Record<string, unknown>;
  onChange: (key: string, value: unknown) => void;
  disabled: boolean;
}

export const toolInputExtras: Record<string, ComponentType<InputExtraProps>> = {
  transcribe: MicRecorder,
};

/** 파일을 넣기 전에 먼저 하는 단계(매니페스트 prepare_label 이 제목) */
export const toolPrepareScreens: Record<string, ComponentType<ToolOptionsProps>> = {
  pdf_sign: SignatureMaker,
};

/** 결과 화면 아래에 덧붙이는 도구별 내용(예: 한글 변환 전후 비교) */
export const toolResultScreens: Record<string, ComponentType<{ jobs: Job[] }>> = {
  hwp_convert: HwpCompare,
  file_rename: RenameResult,
  photo_organize: OrganizeResult,
  subtitle_generate: SubtitleResult,
  transcribe: SpeakerNames,
};
