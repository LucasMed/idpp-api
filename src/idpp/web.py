from __future__ import annotations

# The HTML/JavaScript is intentionally kept together for this minimal browser slice.
# ruff: noqa: E501

APP_HTML = """<!doctype html>
<html lang="en">
  <head>
    <meta charset="utf-8">
    <meta name="viewport" content="width=device-width, initial-scale=1">
    <title>IDPP invoice review</title>
    <style>
      body { font: 16px system-ui, sans-serif; margin: 2rem auto; max-width: 60rem; padding: 0 1rem; }
      form, section { border: 1px solid #ccd3da; border-radius: .5rem; margin: 1rem 0; padding: 1rem; }
      label { display: block; margin: .5rem 0; }
      input, button { font: inherit; padding: .4rem; }
      button { cursor: pointer; }
      table { border-collapse: collapse; width: 100%; }
      th, td { border-bottom: 1px solid #e1e5e9; padding: .45rem; text-align: left; vertical-align: top; }
      .accepted { color: #176b36; } .needs_review, .not_found { color: #9a4100; }
      [hidden] { display: none; }
      #message { white-space: pre-wrap; }
    </style>
  </head>
  <body>
    <h1>IDPP invoice review</h1>
    <p id="message" role="status"></p>
    <form id="login-form">
      <h2>Sign in</h2>
      <label>Username <input name="username" required autocomplete="username"></label>
      <label>Password <input name="password" type="password" required autocomplete="current-password"></label>
      <button>Sign in</button>
    </form>
    <section id="workspace" hidden>
      <h2>Process invoice</h2>
      <form id="upload-form">
        <label>Invoice file <input name="file" type="file" accept=".pdf,.jpg,.jpeg,.png" required></label>
        <button>Upload and process</button>
      </form>
      <form id="status-form">
        <label>Processing run ID <input name="run_id" required></label>
        <button>Load status</button>
      </form>
      <div id="result" hidden></div>
    </section>
    <script>
      let csrfToken = null;
      const message = (text) => { document.querySelector("#message").textContent = text; };
      const api = async (url, options = {}) => {
        const response = await fetch(url, options);
        const body = await response.json().catch(() => ({}));
        if (!response.ok) throw new Error(body.detail || `Request failed (${response.status})`);
        return body;
      };
      const refreshCsrf = async () => {
        csrfToken = (await api("/auth/csrf")).csrf_token;
      };
      const renderRun = (run) => {
        const fields = (run.validation.fields || []).map((field) => `
          <tr>
            <td>${escapeHtml(field.field)}</td>
            <td class="${escapeHtml(field.state)}">${escapeHtml(field.state)}</td>
            <td>${escapeHtml(field.validated_value || field.value || "")}</td>
            <td>${escapeHtml((field.evidence_refs || []).join(", "))}</td>
            <td>${field.state === "accepted" ? "" : `<input data-field="${escapeHtml(field.field)}" value="${escapeHtml(field.value || "")}" maxlength="500">`}</td>
          </tr>`).join("");
        document.querySelector("#result").hidden = false;
        document.querySelector("#result").innerHTML = `
          <h2>Run ${escapeHtml(run.processing_run_id)}</h2>
          <p>Status: <strong>${escapeHtml(run.status)}</strong>; outcome: <strong>${escapeHtml(run.validation.outcome)}</strong></p>
          <p>${escapeHtml(run.validation.reason_code || "No review reason")}</p>
          <table><thead><tr><th>Field</th><th>State</th><th>Value</th><th>Evidence</th><th>Correction</th></tr></thead>
          <tbody>${fields}</tbody></table>
          <button id="save-correction" type="button">Save corrections</button>`;
        document.querySelector("#save-correction").addEventListener("click", async () => {
          try {
            for (const input of document.querySelectorAll("[data-field]")) {
              if (!input.value.trim()) continue;
              await api(`/processing-runs/${encodeURIComponent(run.processing_run_id)}/corrections`, {
                method: "POST",
                headers: {"Content-Type": "application/json", "X-CSRF-Token": csrfToken},
                body: JSON.stringify({field: input.dataset.field, value: input.value})
              });
            }
            await refreshCsrf();
            await loadRun(run.processing_run_id);
            message("Corrections saved.");
          } catch (error) { message(error.message); }
        });
      };
      const escapeHtml = (value) => String(value).replace(/[&<>"']/g, (char) =>
        ({"&":"&amp;", "<":"&lt;", ">":"&gt;", '"':"&quot;", "'":"&#39;"}[char]));
      const loadRun = async (runId) => renderRun(await api(`/processing-runs/${encodeURIComponent(runId)}`));
      document.querySelector("#login-form").addEventListener("submit", async (event) => {
        event.preventDefault();
        try {
          const loginForm = new FormData(event.target);
          const loginCsrf = await api("/auth/login-csrf");
          await api("/auth/login", {
            method: "POST", headers: {"Content-Type": "application/json", "X-CSRF-Token": loginCsrf.csrf_token},
            body: JSON.stringify({username: loginForm.get("username"), password: loginForm.get("password")})
          });
          await refreshCsrf();
          event.target.hidden = true;
          document.querySelector("#workspace").hidden = false;
          message("Signed in.");
        } catch (error) { message(error.message); }
      });
      document.querySelector("#upload-form").addEventListener("submit", async (event) => {
        event.preventDefault();
        try {
          const result = await api("/documents", {
            method: "POST", headers: {"X-CSRF-Token": csrfToken}, body: new FormData(event.target)
          });
          document.querySelector("#status-form input").value = result.processing_run_id;
          renderRun(await api(`/processing-runs/${encodeURIComponent(result.processing_run_id)}`));
          message("Invoice processed.");
        } catch (error) { message(error.message); }
      });
      document.querySelector("#status-form").addEventListener("submit", async (event) => {
        event.preventDefault();
        try { await loadRun(event.target.run_id.value); message("Status loaded."); }
        catch (error) { message(error.message); }
      });
    </script>
  </body>
</html>
"""
