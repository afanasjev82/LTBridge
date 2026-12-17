import { StrictMode } from "react";
import { createRoot } from "react-dom/client";
import "./tokens.css";

const root = document.getElementById("root");
if (root === null) throw new Error("index.html has no #root");
createRoot(root).render(
  <StrictMode>
    <h1>LTBridge</h1>
  </StrictMode>,
);
