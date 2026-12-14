import { app } from "../../scripts/app.js";
app.registerExtension({
  name: "AIMDO5060.MetricsPanel",
  async setup() {
    const panel = document.createElement("div");
    panel.style.cssText = "position:fixed;right:12px;bottom:12px;z-index:1000;background:#161a20;color:#e8edf2;border:1px solid #48515c;border-radius:6px;padding:8px 10px;font:12px monospace;min-width:220px;opacity:.92";
    panel.textContent = "AIMDO5060: waiting";
    document.body.appendChild(panel);
    async function refresh() {
      try {
        const response = await fetch("/aimdo5060/metrics", {cache: "no-store"});
        if (!response.ok) throw new Error(String(response.status));
        const m = await response.json();
        panel.textContent = `AIMDO5060 free ${m.free_vram_mib ?? "n/a"} MiB, used ${m.nvml_used_mib ?? "n/a"} MiB, RSS ${m.process_rss_mib ?? "n/a"} MiB`;
      } catch (error) {
        panel.textContent = `AIMDO5060 unavailable (${error})`;
      }
    }
    refresh();
    setInterval(refresh, 1000);
  },
});
