import React from "react";
import ReactDOM from "react-dom/client";
import App from "./App";
import { RemoteGate } from "./remoteUi";
import "@fontsource-variable/inter/wght.css";
import "./styles.css";
import "./theme.css";
import { applyTheme } from "./lib/theme";

applyTheme();

ReactDOM.createRoot(document.getElementById("root")!).render(
  <React.StrictMode>
    <RemoteGate>
      <App />
    </RemoteGate>
  </React.StrictMode>,
);
