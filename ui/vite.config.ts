import { defineConfig } from "vite";
import react from "@vitejs/plugin-react";

// base "./": pywebview가 ui/dist/index.html을 파일 경로로 띄우므로 상대 경로로 빌드
export default defineConfig({
  base: "./",
  plugins: [react()],
  // 개발용 가짜 백엔드(src/dev)가 ../themes, ../assets 를 읽을 수 있게
  server: { port: 5173, strictPort: true, fs: { allow: [".."] } },
  // 글꼴 조각은 CSS 안에 넣지 않고 파일로(쓰는 글꼴 조각만 읽게)
  build: {
    outDir: "dist",
    emptyOutDir: true,
    target: "es2022",
    chunkSizeWarningLimit: 900,
    assetsInlineLimit: (file: string) => (file.endsWith(".woff2") ? false : undefined),
  },
});
