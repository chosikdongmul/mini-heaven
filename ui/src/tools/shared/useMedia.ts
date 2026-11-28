// 넣은 파일의 미리보기 주소·정보·타임라인을 한 번에 불러온다.
import { useEffect, useState } from "react";
import { getApi } from "../../bridge";
import type { MediaInfo } from "../../types";

export interface MediaState {
  url: string | null;
  info: MediaInfo | null;
  thumbs: string | null;
  peaks: number[];
  loading: boolean;
}

const EMPTY: MediaState = { url: null, info: null, thumbs: null, peaks: [], loading: false };

export function useMedia(path: string | undefined, withTimeline = true): MediaState {
  const [state, setState] = useState<MediaState>(EMPTY);
  useEffect(() => {
    if (!path) {
      setState(EMPTY);
      return;
    }
    let alive = true;
    setState({ ...EMPTY, loading: true });
    void (async () => {
      const api = await getApi();
      const [url, info] = await Promise.all([api.media_url(path), api.media_info(path)]);
      if (!alive) return;
      setState((s) => ({ ...s, url, info, loading: withTimeline }));
      if (withTimeline) {
        const tl = await api.media_timeline(path);
        if (alive) setState((s) => ({ ...s, thumbs: tl.thumbs, peaks: tl.peaks, loading: false }));
      }
    })();
    return () => {
      alive = false;
    };
  }, [path, withTimeline]);
  return state;
}
