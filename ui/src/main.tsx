import { StrictMode } from "react";
import { createRoot } from "react-dom/client";
// 글꼴은 앱에 넣어서 인터넷 없이도 같은 모양으로 보이게 한다(OFL)
import "pretendard/dist/web/variable/pretendardvariable.css";
// 설정에서 고르는 글꼴 조합(Darkroom 과 같은 글꼴, ui/fonts/LICENSES.md). 글자 범위별 조각이라 화면에 쓰인 조각만 읽는다
import "../fonts/lab/font.css";
import "../fonts/engraved/font.css";
import "../fonts/magazine/font.css";
import "../fonts/gallery/font.css";
import "./styles.css";
import { App } from "./shell/App";
import { start } from "./store";

void start();

createRoot(document.getElementById("root")!).render(
  <StrictMode>
    <App />
  </StrictMode>,
);
