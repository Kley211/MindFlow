import React from "react";
import { createRoot } from "react-dom/client";

function App() {
  const apiBaseUrl = import.meta.env.VITE_API_BASE_URL || "http://localhost:8000";
  return <main><h1>MindFlow</h1><p>API: {apiBaseUrl}</p></main>;
}

createRoot(document.getElementById("root")!).render(<React.StrictMode><App /></React.StrictMode>);

