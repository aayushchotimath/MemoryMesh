import { StrictMode } from "react";
import { createRoot } from "react-dom/client";
import { App } from "./App";
import { RouterProvider } from "./router";
import { WorkspaceProvider } from "./workspace";
import "./styles.css";

createRoot(document.getElementById("root")!).render(
  <StrictMode>
    <RouterProvider>
      <WorkspaceProvider>
        <App />
      </WorkspaceProvider>
    </RouterProvider>
  </StrictMode>,
);
