# engines

외부 엔진(FFmpeg, yt-dlp, Deno, 7-Zip, Ghostscript)이 들어가는 곳. git에는 넣지 않는다.

```powershell
.\.venv\Scripts\python scripts\fetch_engines.py
```

받은 버전과 주소는 `versions.json`에 남는다. 코드는 엔진을 `app/core/engines.py`로만 찾는다.
