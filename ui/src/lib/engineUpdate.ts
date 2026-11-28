// 엔진 업데이트(설정 화면, 다운로드 실패 화면에서 함께 씀). 결과를 짧은 알림으로 알려 준다.
import { getApi } from "../bridge";
import { t, tDynamic } from "../i18n";
import { toast } from "../store";
import type { UpdateResult } from "../types";

const NAMES: Record<string, string> = { "yt-dlp": "yt-dlp", deno: "Deno" };

export function describeUpdate(result: UpdateResult): string {
  if (!result.ok) return tDynamic(`update.error.${result.code}`, {}, "update.error.failed");
  if (!result.updated.length) return t("update.upToDate");
  return t("update.done", {
    list: result.updated.map((u) => `${NAMES[u.id] ?? u.id} ${u.to}`).join(", "),
  });
}

export async function updateEnginesWithToast(): Promise<UpdateResult> {
  const result = await (await getApi()).update_engines();
  toast(describeUpdate(result));
  return result;
}
