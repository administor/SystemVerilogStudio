// ============================================================================
// SystemVerilogStudio
// Copyright (c) 2026 Simon. All Rights Reserved By Simon.
// Author: Simon
// Version: 0.1.0
// Developed: 2026-12
// Contact: 1470240938@qq.com
// License: Non-commercial use only. Commercial use requires permission.
// Notice: Developed with the assistance of AI. Development is in progress.
// ============================================================================
/* ============================================================================
 * SystemVerilogStudio — cloud configuration (P0).
 *
 * Injects `window.SV_CLOUD = { API_BASE, WS_BASE }` so the frontend can point
 * at a remote gateway instead of the same-origin local webapp.
 *
 * Resolution order (lowest -> highest precedence):
 *   1. same-origin default  (API_BASE = "", WS_BASE = "")
 *   2. window.SV_CLOUD_API_BASE / window.SV_CLOUD_WS_BASE if pre-set elsewhere
 *   3. ?api=<url>&ws=<url> query parameters (handy for quick cloud demos)
 *
 * With the default (empty) API_BASE the app keeps talking to the local
 * `127.0.0.1:8765` webapp it was served from (full backward compatibility).
 * ==========================================================================*/
(function () {
  "use strict";
  var params = new URLSearchParams(window.location.search);
  var apiBase = params.get("api") || window.SV_CLOUD_API_BASE || "";
  var wsBase = params.get("ws") || window.SV_CLOUD_WS_BASE || "";
  window.SV_CLOUD = {
    API_BASE: apiBase,
    WS_BASE: wsBase,
  };
})();
