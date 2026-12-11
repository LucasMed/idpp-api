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
      :root {
        --color-background: #f3f6f9;
        --color-surface: #ffffff;
        --color-surface-muted: #f8fafc;
        --color-border: #d7e0e8;
        --color-border-strong: #b8c5d1;
        --color-text: #1d2935;
        --color-text-muted: #5e6d7b;
        --color-primary: #245c8f;
        --color-primary-hover: #19486f;
        --color-primary-soft: #e8f1f8;
        --color-success: #176b36;
        --color-success-soft: #e8f5ed;
        --color-warning: #9a4100;
        --color-warning-soft: #fff3e8;
        --color-danger: #a63232;
        --font-family: system-ui, -apple-system, BlinkMacSystemFont, "Segoe UI", sans-serif;
        --font-size-base: 1rem;
        --line-height-base: 1.5;
        --space-1: .25rem;
        --space-2: .5rem;
        --space-3: .75rem;
        --space-4: 1rem;
        --space-5: 1.5rem;
        --space-6: 2rem;
        --radius-sm: .375rem;
        --radius-md: .625rem;
        --shadow-sm: 0 1px 2px rgb(22 36 50 / 8%);
        --shadow-md: 0 8px 24px rgb(22 36 50 / 8%);
        --focus-ring: 0 0 0 3px rgb(36 92 143 / 24%);
      }

      * { box-sizing: border-box; }
      body {
        background: var(--color-background);
        color: var(--color-text);
        font: var(--font-size-base) / var(--line-height-base) var(--font-family);
        margin: 0;
        min-width: 20rem;
        overflow-x: hidden;
      }
      .app-layout { display: grid; grid-template-columns: 1fr; min-height: 100vh; }
      .app-sidebar {
        background: #1d2b3a;
        color: #dce8f2;
        display: none;
        padding: var(--space-5) var(--space-4);
      }
      .brand { align-items: center; display: flex; gap: var(--space-2); margin-bottom: var(--space-6); }
      .brand-mark {
        align-items: center;
        background: var(--color-primary);
        border-radius: var(--radius-sm);
        color: #fff;
        display: flex;
        font-size: .75rem;
        font-weight: 800;
        height: 2rem;
        justify-content: center;
        width: 2rem;
      }
      .brand-name { color: #fff; font-size: 1.125rem; font-weight: 750; letter-spacing: .02em; }
      .sidebar-label {
        color: #91a5b8;
        font-size: .6875rem;
        font-weight: 750;
        letter-spacing: .1em;
        margin: 0 0 var(--space-2);
        text-transform: uppercase;
      }
      .sidebar-item {
        align-items: center;
        border-radius: var(--radius-sm);
        color: #dce8f2;
        display: flex;
        font-size: .9375rem;
        gap: var(--space-2);
        padding: var(--space-3);
      }
      .sidebar-nav { display: grid; gap: var(--space-1); }
      .sidebar-item[hidden] { display: none; }
      .sidebar-item:focus-visible {
        box-shadow: var(--focus-ring);
        outline: none;
      }
      .sidebar-item.active { background: rgb(255 255 255 / 12%); color: #fff; font-weight: 700; }
      .sidebar-item-marker { background: #79b4df; border-radius: 999px; height: .45rem; width: .45rem; }
      .sidebar-note {
        border-top: 1px solid rgb(255 255 255 / 12%);
        color: #91a5b8;
        font-size: .8125rem;
        line-height: 1.45;
        margin-top: var(--space-6);
        padding-top: var(--space-4);
      }
      .app-main { min-width: 0; }
      .app-shell { margin: 0 auto; max-width: 72rem; padding: var(--space-6) var(--space-5); }
      .app-header {
        background: var(--color-surface);
        border-bottom: 1px solid var(--color-border);
        display: none;
        padding: var(--space-4) var(--space-5);
      }
      .app-header-inner { align-items: flex-start; display: flex; justify-content: space-between; margin: 0 auto; max-width: 72rem; width: 100%; }
      .app-header h1 { font-size: clamp(1.75rem, 3vw, 2.25rem); letter-spacing: -.025em; margin: 0; }
      .app-header p { color: var(--color-text-muted); margin: var(--space-2) 0 0; }
      .header-context { color: var(--color-text-muted); font-size: .8125rem; padding-top: var(--space-2); text-align: right; }
      .header-context strong { color: var(--color-text); display: block; font-size: .875rem; }
      .header-user { align-items: center; display: flex; gap: var(--space-3); }
      .user-identity { text-align: right; }
      .user-name { color: var(--color-text); display: block; font-size: .875rem; font-weight: 700; }
      .user-role { color: var(--color-text-muted); display: block; font-size: .75rem; }
      .logout-button {
        background: transparent;
        border-color: var(--color-border-strong);
        color: var(--color-text);
        padding: var(--space-2) var(--space-3);
      }
      .logout-button:hover { background: var(--color-surface-muted); border-color: var(--color-primary); color: var(--color-primary); }
      .login-card { margin: 0 auto; max-width: 28rem; }
      .login-brand { align-items: center; display: flex; gap: var(--space-3); margin-bottom: var(--space-5); }
      .login-brand .brand-mark { flex: 0 0 auto; }
      .login-brand strong { color: var(--color-text); font-size: 1.25rem; }
      .login-kicker { color: var(--color-text-muted); font-size: .875rem; margin: 0; }
      .session-loading {
        color: var(--color-text-muted);
        margin: 0 auto var(--space-4);
        max-width: 28rem;
        text-align: center;
      }
      body.session-loading .login-card { opacity: .35; pointer-events: none; }
      body.authenticated .app-layout { grid-template-columns: 15rem minmax(0, 1fr); }
      body.authenticated .app-sidebar { display: block; }
      body.authenticated .app-header { display: block; }
      .message {
        border-radius: var(--radius-sm);
        border-left: 3px solid transparent;
        min-height: 1.5rem;
        padding: var(--space-2) var(--space-3);
      }
      .message:empty { padding: 0; }
      .message[data-tone="info"] { background: var(--color-primary-soft); border-left-color: var(--color-primary); color: var(--color-primary); }
      .message[data-tone="loading"] { background: var(--color-surface-muted); border-left-color: var(--color-border-strong); color: var(--color-text-muted); }
      .message[data-tone="success"] { background: var(--color-success-soft); border-left-color: var(--color-success); color: var(--color-success); }
      .message[data-tone="error"] { background: var(--color-warning-soft); border-left-color: var(--color-warning); color: var(--color-warning); }
      form, section {
        background: var(--color-surface);
        border: 1px solid var(--color-border);
        border-radius: var(--radius-md);
        box-shadow: var(--shadow-sm);
        margin: var(--space-4) 0;
        padding: var(--space-5);
      }
      form h2, section h2 { font-size: 1.25rem; margin: 0 0 var(--space-2); }
      form p, section p { color: var(--color-text-muted); margin: 0 0 var(--space-4); }
      form h3, section h3 { font-size: 1rem; margin: 0 0 var(--space-3); }
      label { color: var(--color-text); display: block; font-weight: 600; margin: var(--space-4) 0; }
      input, button, select { font: inherit; min-height: 2.75rem; }
      input {
        background: var(--color-surface);
        border: 1px solid var(--color-border-strong);
        border-radius: var(--radius-sm);
        color: var(--color-text);
        display: block;
        margin-top: var(--space-2);
        padding: .625rem .75rem;
        width: 100%;
      }
      select {
        appearance: none;
        background-color: var(--color-surface);
        background-image: linear-gradient(45deg, transparent 50%, var(--color-primary) 50%), linear-gradient(135deg, var(--color-primary) 50%, transparent 50%);
        background-position: calc(100% - 1rem) 50%, calc(100% - .7rem) 50%;
        background-repeat: no-repeat;
        background-size: .35rem .35rem, .35rem .35rem;
        border: 1px solid var(--color-border-strong);
        border-radius: var(--radius-sm);
        color: var(--color-text);
        padding: .625rem 2.25rem .625rem .75rem;
        width: 100%;
      }
      input[type="checkbox"] {
        appearance: none;
        background: var(--color-surface);
        border: 1px solid var(--color-border-strong);
        border-radius: .3rem;
        cursor: pointer;
        display: inline-grid;
        margin: 0;
        min-height: 1.25rem;
        padding: 0;
        place-content: center;
        vertical-align: middle;
        width: 1.25rem;
      }
      input[type="checkbox"]::before {
        border-bottom: 2px solid #fff;
        border-left: 2px solid #fff;
        content: "";
        height: .35rem;
        transform: rotate(-45deg) scale(0);
        transition: transform .1s ease;
        width: .7rem;
      }
      input[type="checkbox"]:checked { background: var(--color-primary); border-color: var(--color-primary); }
      input[type="checkbox"]:checked::before { transform: rotate(-45deg) scale(1); }
      input:focus, select:focus-visible, button:focus-visible {
        border-color: var(--color-primary);
        box-shadow: var(--focus-ring);
        outline: none;
      }
      button {
        background: var(--color-primary);
        border: 1px solid var(--color-primary);
        border-radius: var(--radius-sm);
        color: #fff;
        cursor: pointer;
        font-weight: 650;
        padding: .625rem 1rem;
        transition: background-color .15s ease, border-color .15s ease;
      }
      button:hover { background: var(--color-primary-hover); border-color: var(--color-primary-hover); }
      button:disabled { cursor: not-allowed; opacity: .6; }
      button[aria-busy="true"] { cursor: progress; }
      table { border-collapse: collapse; margin: var(--space-4) 0; width: 100%; }
      .table-container { overflow-x: auto; }
      th, td {
        border-bottom: 1px solid var(--color-border);
        padding: var(--space-3);
        text-align: left;
        vertical-align: top;
      }
      th { background: var(--color-surface-muted); color: var(--color-text-muted); font-size: .875rem; }
      tbody tr:last-child td { border-bottom: 0; }
      td input { margin-top: 0; min-width: 10rem; }
      .result-header {
        align-items: flex-start;
        display: flex;
        gap: var(--space-4);
        justify-content: space-between;
      }
      .review-layout { display: grid; gap: var(--space-5); grid-template-columns: minmax(14rem, .34fr) minmax(0, 1fr); }
      .case-context { align-self: start; background: var(--color-surface-muted); border: 1px solid var(--color-border); border-radius: var(--radius-sm); padding: var(--space-4); }
      .case-context h3 { margin-bottom: var(--space-4); }
      .case-context-item { border-bottom: 1px solid var(--color-border); padding: var(--space-3) 0; }
      .case-context-item:first-of-type { padding-top: 0; }
      .case-context-item:last-of-type { border-bottom: 0; padding-bottom: 0; }
      .case-context-label { color: var(--color-text-muted); display: block; font-size: .75rem; margin-bottom: var(--space-1); }
      .case-context-value { display: block; overflow-wrap: anywhere; }
      .document-preview { background: var(--color-surface); border: 1px solid var(--color-border); border-radius: var(--radius-sm); margin-top: var(--space-4); overflow: hidden; }
      .document-preview h4 { background: var(--color-surface-muted); border-bottom: 1px solid var(--color-border); font-size: .875rem; margin: 0; padding: var(--space-3); }
      .document-preview img, .document-preview iframe { border: 0; display: block; min-height: 20rem; width: 100%; }
      .document-preview img { height: auto; min-height: 0; object-fit: contain; }
      .case-actions { display: flex; flex-wrap: wrap; gap: var(--space-2); margin-top: var(--space-4); }
      .case-actions .secondary { background: transparent; border-color: var(--color-border-strong); color: var(--color-text); }
      .case-actions .secondary:hover { background: var(--color-surface); border-color: var(--color-primary); color: var(--color-primary); }
      .run-review { min-width: 0; }
      .field-list { display: grid; gap: var(--space-3); margin: var(--space-4) 0; }
      .field-card { background: var(--color-surface); border: 1px solid var(--color-border); border-left: 3px solid var(--color-border-strong); border-radius: var(--radius-sm); padding: var(--space-4); }
      .field-card.accepted { border-left-color: var(--color-success); }
      .field-card.needs_review, .field-card.not_found { border-left-color: var(--color-warning); }
      .field-header { align-items: flex-start; display: flex; justify-content: space-between; gap: var(--space-3); }
      .field-header h4 { font-size: 1rem; margin: 0; }
      .field-values { display: grid; gap: var(--space-3); grid-template-columns: repeat(2, minmax(0, 1fr)); margin-top: var(--space-3); }
      .field-value-label { color: var(--color-text-muted); display: block; font-size: .75rem; margin-bottom: var(--space-1); }
      .field-value-content { display: block; overflow-wrap: anywhere; }
      .field-evidence, .field-reason { color: var(--color-text-muted); font-size: .8125rem; margin: var(--space-3) 0 0; }
      .field-correction { font-size: .875rem; margin-bottom: 0; }
      .history-panel { box-shadow: none; margin: var(--space-5) 0 0; }
      .verification-grid { display: grid; gap: var(--space-2); grid-template-columns: repeat(3, minmax(0, 1fr)); }
      .verification-item { background: var(--color-surface-muted); border: 1px solid var(--color-border); border-radius: var(--radius-sm); padding: var(--space-3); }
      .verification-item strong { display: block; font-size: .875rem; margin-top: var(--space-1); }
      .history-list { list-style: none; margin: var(--space-3) 0 0; padding: 0; }
      .history-list li { border-bottom: 1px solid var(--color-border); padding: var(--space-2) 0; }
      .history-list li:last-child { border-bottom: 0; }
      .history-list small { color: var(--color-text-muted); display: block; margin-top: var(--space-1); }
      .upload-dropzone { background: var(--color-surface-muted); border: 1px dashed var(--color-border-strong); border-radius: var(--radius-sm); padding: var(--space-5); text-align: center; }
      .upload-dropzone.is-dragging, .upload-dropzone:focus-within { background: var(--color-primary-soft); border-color: var(--color-primary); box-shadow: var(--focus-ring); }
      .upload-dropzone strong { display: block; }
      .upload-dropzone p { margin: var(--space-1) 0 var(--space-3); }
      .upload-dropzone input { margin: 0 auto; max-width: 20rem; }
      .upload-file-name { color: var(--color-primary); display: block; font-size: .875rem; font-weight: 650; margin-top: var(--space-3); overflow-wrap: anywhere; }
      .user-list { display: grid; gap: var(--space-3); list-style: none; margin: var(--space-4) 0 0; padding: 0; }
      .user-row { align-items: center; border: 1px solid var(--color-border); border-radius: var(--radius-sm); display: grid; gap: var(--space-3); grid-template-columns: minmax(10rem, 1fr) 8rem 7rem auto; padding: var(--space-3); }
      .user-row input, .user-row select { margin: 0; width: 100%; }
      .user-row input[type="checkbox"] { width: auto; }
      .user-state { align-items: center; color: var(--color-text-muted); display: flex; font-size: .8125rem; gap: var(--space-1); }
      @media (max-width: 52rem) {
        .user-row { grid-template-columns: 1fr 1fr; }
        .user-row .user-name-input { grid-column: 1 / -1; }
      }
      .field-correction input { margin-top: var(--space-1); }
      .result-eyebrow {
        color: var(--color-text-muted);
        font-size: .75rem;
        font-weight: 700;
        letter-spacing: .08em;
        margin: 0 0 var(--space-1);
        text-transform: uppercase;
      }
      .status-badge {
        background: var(--color-primary-soft);
        border: 1px solid #b9d1e4;
        border-radius: 999px;
        color: var(--color-primary);
        font-size: .8125rem;
        font-weight: 700;
        padding: var(--space-1) var(--space-3);
        white-space: nowrap;
      }
      .result-summary {
        display: grid;
        gap: var(--space-3);
        grid-template-columns: repeat(2, minmax(0, 1fr));
        margin: var(--space-4) 0;
      }
      .summary-item {
        background: var(--color-surface-muted);
        border: 1px solid var(--color-border);
        border-radius: var(--radius-sm);
        padding: var(--space-3);
      }
      .summary-item span {
        color: var(--color-text-muted);
        display: block;
        font-size: .8125rem;
        margin-bottom: var(--space-1);
      }
      .summary-item strong { overflow-wrap: anywhere; }
      .empty-state {
        background: var(--color-surface-muted);
        border: 1px dashed var(--color-border-strong);
        border-radius: var(--radius-sm);
        color: var(--color-text-muted);
        margin: var(--space-4) 0;
        padding: var(--space-5);
        text-align: center;
      }
      .empty-state strong { color: var(--color-text); display: block; margin-bottom: var(--space-1); }
      .empty-state p { margin: 0; }
      .dashboard-heading { align-items: flex-start; display: flex; justify-content: space-between; }
      .dashboard-heading h3 { margin-bottom: var(--space-1); }
      .dashboard-heading p { margin-bottom: 0; }
      .metrics-grid { display: grid; gap: var(--space-3); grid-template-columns: repeat(4, minmax(0, 1fr)); margin: var(--space-5) 0; }
      .metric-card { background: var(--color-surface-muted); border: 1px solid var(--color-border); border-radius: var(--radius-sm); padding: var(--space-3); }
      .metric-label { color: var(--color-text-muted); display: block; font-size: .8125rem; }
      .metric-value { color: var(--color-text); display: block; font-size: 1.5rem; font-weight: 750; margin-top: var(--space-1); }
      .dashboard-filters { align-items: end; border-top: 1px solid var(--color-border); display: flex; flex-wrap: wrap; gap: var(--space-3); padding-top: var(--space-4); }
      .dashboard-filters label { flex: 1 1 10rem; margin: 0; }
      .dashboard-filters .checkbox-filter, .queue-filters .checkbox-filter { align-items: center; display: flex; flex: 0 0 auto; gap: var(--space-2); min-height: 2.75rem; }
      .dashboard-filters .checkbox-filter input, .queue-filters .checkbox-filter input { flex: 0 0 1.25rem; margin: 0; width: 1.25rem; }
      .dashboard-filters select { background: var(--color-surface); border: 1px solid var(--color-border-strong); border-radius: var(--radius-sm); display: block; font: inherit; margin-top: var(--space-1); padding: .5rem; width: 100%; }
      .dashboard-filters input[type="checkbox"] { display: inline-block; margin: 0 var(--space-1) 0 0; width: auto; }
      .dashboard-grid { display: grid; gap: var(--space-4); grid-template-columns: repeat(2, minmax(0, 1fr)); }
      .dashboard-panel { box-shadow: none; margin: 0; }
      .dashboard-list { list-style: none; margin: 0; padding: 0; }
      .dashboard-list li { border-bottom: 1px solid var(--color-border); padding: var(--space-3) 0; }
      .dashboard-list li:last-child { border-bottom: 0; }
      .dashboard-list strong { display: block; overflow-wrap: anywhere; }
      .dashboard-list small { color: var(--color-text-muted); display: block; margin-top: var(--space-1); }
      .dashboard-list .status-badge { display: inline-block; margin-top: var(--space-2); }
      .dashboard-panel .empty-state { margin: var(--space-3) 0 0; }
      .queue-heading { align-items: flex-start; display: flex; justify-content: space-between; }
      .queue-heading p { margin-bottom: 0; }
      .queue-filters { align-items: end; border-top: 1px solid var(--color-border); display: flex; flex-wrap: wrap; gap: var(--space-3); padding-top: var(--space-4); }
      .queue-filters label { flex: 1 1 9rem; margin: 0; }
      .queue-filters select { background: var(--color-surface); border: 1px solid var(--color-border-strong); border-radius: var(--radius-sm); display: block; font: inherit; margin-top: var(--space-1); padding: .5rem; width: 100%; }
      .queue-list { list-style: none; margin: var(--space-4) 0 0; padding: 0; }
      .queue-item { align-items: center; border-bottom: 1px solid var(--color-border); display: flex; gap: var(--space-4); justify-content: space-between; padding: var(--space-4) 0; }
      .queue-item:last-child { border-bottom: 0; }
      .queue-item-content { min-width: 0; }
      .queue-item-content strong { display: block; overflow-wrap: anywhere; }
      .queue-item-content small { color: var(--color-text-muted); display: block; margin-top: var(--space-1); }
      .queue-item .status-badge { display: inline-block; margin-top: var(--space-2); }
      @media (max-width: 52rem) {
        body.authenticated .app-layout { grid-template-columns: 1fr; }
        body.authenticated .app-sidebar { border-bottom: 1px solid rgb(255 255 255 / 12%); padding: var(--space-3) var(--space-4); }
        body.authenticated .brand { margin-bottom: var(--space-3); }
        body.authenticated .sidebar-nav { grid-template-columns: repeat(auto-fit, minmax(8rem, 1fr)); }
        body.authenticated .sidebar-note { display: none; }
        .app-header { padding: var(--space-4); }
        .app-header-inner { flex-direction: column; gap: var(--space-3); }
        .header-user { justify-content: space-between; width: 100%; }
        .user-identity { text-align: left; }
        .app-shell { padding: var(--space-4); }
        .metrics-grid { grid-template-columns: repeat(2, minmax(0, 1fr)); }
        .dashboard-grid { grid-template-columns: 1fr; }
        .review-layout { grid-template-columns: 1fr; }
        .result-summary, .field-values { grid-template-columns: 1fr; }
        .verification-grid { grid-template-columns: 1fr; }
        .queue-item { align-items: flex-start; flex-direction: column; }
      }
      .review-note {
        background: var(--color-warning-soft);
        border-left: 3px solid var(--color-warning);
        color: var(--color-warning);
        padding: var(--space-3);
      }
      .action-row { display: flex; flex-wrap: wrap; gap: var(--space-2); }
      .accepted {
        background: var(--color-success-soft);
        color: var(--color-success);
        font-weight: 650;
      }
      .needs_review, .not_found {
        background: var(--color-warning-soft);
        color: var(--color-warning);
        font-weight: 650;
      }
      #correction-preview { background: var(--color-primary-soft); border-color: #b9d1e4; box-shadow: none; }
      #correction-preview button:first-of-type {
        background: transparent;
        border-color: var(--color-primary);
        color: var(--color-primary);
        margin-right: var(--space-2);
      }
      #correction-preview button:first-of-type:hover { background: #dcebf5; }
      #correction-preview .action-row { margin-top: var(--space-4); }
      [hidden] { display: none; }
      #message { white-space: pre-wrap; }
    </style>
  </head>
  <body>
    <div class="app-layout">
      <aside class="app-sidebar" aria-label="Backoffice navigation">
        <div class="brand"><span class="brand-mark">ID</span><span class="brand-name">IDPP</span></div>
        <p class="sidebar-label">Backoffice</p>
        <nav class="sidebar-nav" aria-label="Sections">
          <a class="sidebar-item active" data-roles="submitter,reviewer,admin" href="#dashboard" aria-current="page"><span class="sidebar-item-marker"></span>Dashboard</a>
          <a class="sidebar-item" data-roles="reviewer,admin" href="#review-queue"><span class="sidebar-item-marker"></span>Review queue</a>
          <a class="sidebar-item" data-roles="reviewer,admin" href="#dashboard-documents-title"><span class="sidebar-item-marker"></span>Documents</a>
          <a class="sidebar-item" data-roles="submitter,reviewer,admin" href="#workspace"><span class="sidebar-item-marker"></span>Upload</a>
          <a class="sidebar-item" data-roles="admin" href="#workspace"><span class="sidebar-item-marker"></span>Users</a>
        </nav>
        <p class="sidebar-note">Document processing workflow for extraction and human review.</p>
      </aside>
      <div class="app-main">
        <header class="app-header">
          <div class="app-header-inner">
            <div>
              <h1>Invoice review</h1>
              <p>Process documents and review extracted invoice data.</p>
            </div>
            <div class="header-user">
              <div class="user-identity">
                <span id="current-user-name" class="user-name"></span>
                <span id="current-user-role" class="user-role"></span>
              </div>
              <button id="logout-button" class="logout-button" type="button">Sign out</button>
            </div>
          </div>
        </header>
        <main class="app-shell">
          <p id="message" class="message" role="status" aria-live="polite"></p>
    <form id="login-form" class="login-card" aria-labelledby="login-title">
      <div class="login-brand">
        <span class="brand-mark">ID</span>
        <div><strong>IDPP</strong><p class="login-kicker">Invoice document processing</p></div>
      </div>
      <h2 id="login-title">Sign in</h2>
      <label>Username <input name="username" required autocomplete="username"></label>
      <label>Password <input name="password" type="password" required autocomplete="current-password"></label>
      <button type="submit">Sign in</button>
    </form>
    <p id="session-loading" class="session-loading" role="status" aria-live="polite" hidden>Checking your session…</p>
    <section id="workspace" aria-labelledby="workspace-title" hidden>
      <h2 id="workspace-title">Process invoice</h2>
      <p>Upload an invoice or load an existing processing run to review its extracted fields.</p>
      <section id="dashboard" aria-labelledby="dashboard-title">
        <div class="dashboard-heading">
          <div><h3 id="dashboard-title">Operational overview</h3><p>Work visible to your role.</p></div>
          <button id="refresh-dashboard" type="button">Refresh</button>
        </div>
        <div id="dashboard-metrics" class="metrics-grid"></div>
        <div id="dashboard-filters" class="dashboard-filters" hidden>
          <label>Status
            <select id="dashboard-status-filter">
              <option value="">All statuses</option>
              <option value="open">Open</option>
              <option value="in_review">In Review</option>
              <option value="resolved">Resolved</option>
              <option value="cancelled">Cancelled</option>
            </select>
          </label>
          <label>Priority
            <select id="dashboard-priority-filter">
              <option value="">All priorities</option>
              <option value="high">High</option>
              <option value="normal">Normal</option>
              <option value="low">Low</option>
            </select>
          </label>
          <label class="checkbox-filter"><input id="dashboard-assigned-filter" type="checkbox"> My cases</label>
        </div>
        <div class="dashboard-grid">
          <section class="dashboard-panel" aria-labelledby="dashboard-cases-title">
            <h3 id="dashboard-cases-title">Cases requiring attention</h3>
            <div id="dashboard-cases"></div>
          </section>
          <section class="dashboard-panel" aria-labelledby="dashboard-documents-title">
            <h3 id="dashboard-documents-title">Latest documents</h3>
            <div id="dashboard-documents"></div>
          </section>
        </div>
      </section>
      <section id="review-queue" data-roles="reviewer,admin" aria-labelledby="review-queue-title">
        <div class="queue-heading">
          <div><h3 id="review-queue-title">Review queue</h3><p>Cases that require reviewer attention.</p></div>
          <button id="refresh-queue" type="button">Refresh</button>
        </div>
        <div class="queue-filters">
          <label>Status
            <select id="queue-status-filter">
              <option value="">All statuses</option>
              <option value="open">Open</option>
              <option value="in_review">In Review</option>
              <option value="resolved">Resolved</option>
              <option value="cancelled">Cancelled</option>
            </select>
          </label>
          <label>Priority
            <select id="queue-priority-filter">
              <option value="">All priorities</option>
              <option value="high">High</option>
              <option value="normal">Normal</option>
              <option value="low">Low</option>
            </select>
          </label>
          <label>Order
            <select id="queue-sort">
              <option value="priority">Priority</option>
              <option value="oldest">Oldest first</option>
              <option value="newest">Newest first</option>
            </select>
          </label>
          <label class="checkbox-filter"><input id="queue-assigned-filter" type="checkbox"> My cases</label>
        </div>
        <div id="review-queue-list"></div>
      </section>
      <section id="admin-users" data-roles="admin" aria-labelledby="admin-users-title" hidden>
        <div class="queue-heading">
          <div><h3 id="admin-users-title">User administration</h3><p>Manage accounts, roles, and active access.</p></div>
          <button id="refresh-users" type="button">Refresh</button>
        </div>
        <form id="create-user-form">
          <h3>Create user</h3>
          <label>Username<input name="username" required maxlength="120"></label>
          <label>Temporary password<input name="password" type="password" required maxlength="1024"></label>
          <label>Role<select name="role"><option value="submitter">Submitter</option><option value="reviewer">Reviewer</option><option value="admin">Admin</option></select></label>
          <button type="submit">Create user</button>
        </form>
        <div id="users-list"></div>
      </section>
      <form id="upload-form" aria-labelledby="upload-title">
        <h3 id="upload-title">Upload document</h3>
        <div id="upload-dropzone" class="upload-dropzone" role="button" tabindex="0" aria-controls="invoice-file">
          <strong>Drop an invoice here</strong>
          <p>or choose a PDF, JPEG, or PNG file</p>
          <input id="invoice-file" name="file" type="file" accept=".pdf,.jpg,.jpeg,.png" aria-label="Invoice file" required>
          <span id="upload-file-name" class="upload-file-name">No file selected</span>
        </div>
        <button type="submit">Upload and process</button>
      </form>
      <form id="status-form" aria-labelledby="status-title">
        <h3 id="status-title">Load processing run</h3>
        <label>Processing run ID <input name="run_id" required></label>
        <button type="submit">Load status</button>
      </form>
      <div id="result" hidden></div>
        </section>
        </main>
      </div>
    </div>
    <script>
      let csrfToken = null;
      const message = (text, tone = "info") => {
        const status = document.querySelector("#message");
        status.textContent = text;
        if (text) status.dataset.tone = tone;
        else delete status.dataset.tone;
      };
      let currentUser = null;
      const api = async (url, options = {}) => {
        const response = await fetch(url, options);
        const body = await response.json().catch(() => ({}));
        if (!response.ok) {
          const error = new Error(body.detail || `Request failed (${response.status})`);
          error.status = response.status;
          if (response.status === 401 && currentUser) showLoginView("Your session expired. Please sign in again.", "error");
          throw error;
        }
        return body;
      };
      const formatStateLabel = (value) => String(value)
        .replaceAll("_", " ")
        .replace(/\\b\\w/g, (character) => character.toUpperCase());
      const setButtonBusy = (button, busy, busyLabel) => {
        if (!button) return;
        if (busy) {
          button.dataset.idppDefaultLabel = button.textContent;
          button.textContent = busyLabel;
          button.disabled = true;
          button.setAttribute("aria-busy", "true");
        } else {
          button.textContent = button.dataset.idppDefaultLabel || button.textContent;
          button.disabled = false;
          button.removeAttribute("aria-busy");
          delete button.dataset.idppDefaultLabel;
        }
      };
      const refreshCsrf = async () => {
        csrfToken = (await api("/auth/csrf")).csrf_token;
      };
      const formatRoleLabel = (role) => formatStateLabel(role);
      const applyRoleVisibility = (role) => {
        document.querySelectorAll("[data-roles]").forEach((item) => {
          const roles = item.dataset.roles.split(",");
          item.hidden = !roles.includes(role);
        });
      };
      const dashboardState = {cases: [], documents: [], attempts: []};
      const reviewCaseDetails = new Map();
      const canReviewCases = () => currentUser && ["reviewer", "admin"].includes(currentUser.role);
      const formatDate = (value) => value ? new Date(value).toLocaleString() : "Date unavailable";
      const dashboardEmpty = (text) => `<div class="empty-state"><strong>${escapeHtml(text)}</strong><p>There is nothing to show here yet.</p></div>`;
      const hydrateReviewCaseDetails = async () => {
        reviewCaseDetails.clear();
        await Promise.all(dashboardState.cases.slice(0, 20).map(async (item) => {
          try {
            reviewCaseDetails.set(item.id, await api(`/review-cases/${encodeURIComponent(item.id)}`));
          } catch (error) {
            if (error.status !== 404) console.warn("Unable to load review case details.", error);
          }
        }));
      };
      const renderReviewQueue = () => {
        const statusFilter = document.querySelector("#queue-status-filter").value;
        const priorityFilter = document.querySelector("#queue-priority-filter").value;
        const sortOrder = document.querySelector("#queue-sort").value;
        const assignedFilter = document.querySelector("#queue-assigned-filter").checked;
        const priorityRank = {high: 0, normal: 1, low: 2};
        const visibleCases = dashboardState.cases
          .filter((item) =>
            (!statusFilter || item.status === statusFilter) &&
            (!priorityFilter || item.priority === priorityFilter) &&
            (!assignedFilter || item.assigned_reviewer_user_id === currentUser.id)
          )
          .sort((left, right) => {
            if (sortOrder === "oldest") return left.created_at.localeCompare(right.created_at);
            if (sortOrder === "newest") return right.created_at.localeCompare(left.created_at);
            return (priorityRank[left.priority] ?? 9) - (priorityRank[right.priority] ?? 9);
          });
        const list = document.querySelector("#review-queue-list");
        list.innerHTML = visibleCases.length
          ? `<ul class="queue-list">${visibleCases.map((item) => {
              const detail = reviewCaseDetails.get(item.id);
              const documentName = detail?.document?.original_filename || "Review case";
              const submitter = detail?.document?.submitted_by_username || "Submitter unavailable";
              return `<li class="queue-item">
                <div class="queue-item-content">
                  <strong>${escapeHtml(documentName)}</strong>
                  <small>${escapeHtml(submitter)} · ${escapeHtml(formatDate(item.created_at))}</small>
                  <span class="status-badge">${escapeHtml(formatStateLabel(item.status))} · ${escapeHtml(formatStateLabel(item.priority))}</span>
                </div>
                <button class="open-case-button" data-case-id="${escapeHtml(item.id)}" type="button">Open case</button>
              </li>`;
            }).join("")}</ul>`
          : dashboardEmpty("No review cases match the current filters.");
      };
      const loadReviewCase = async (caseId, button) => {
        setButtonBusy(button, true, "Opening…");
        message("Loading review case…", "loading");
        try {
          const detail = await api(`/review-cases/${encodeURIComponent(caseId)}`);
          if (detail.current_run?.processing_run_id) {
            try {
              detail.verification = await api(`/processing-runs/${encodeURIComponent(detail.current_run.processing_run_id)}/verification`);
            } catch (error) {
              detail.verification = null;
            }
          }
          currentCase = detail;
          reviewCaseDetails.set(caseId, detail);
          if (detail.current_run?.processing_run_id) {
            document.querySelector("#status-form input").value = detail.current_run.processing_run_id;
            await loadRun(detail.current_run.processing_run_id);
          }
          document.querySelector("#result").scrollIntoView({behavior: "smooth", block: "start"});
          message("Review case loaded.", "success");
        } catch (error) {
          message(error.message, "error");
        } finally {
          setButtonBusy(button, false);
        }
      };
      const renderDashboard = () => {
        const metrics = document.querySelector("#dashboard-metrics");
        const cases = dashboardState.cases;
        const attempts = dashboardState.attempts;
        const caseCounts = {
          open: cases.filter((item) => item.status === "open").length,
          in_review: cases.filter((item) => item.status === "in_review").length,
          resolved: cases.filter((item) => item.status === "resolved").length,
          cancelled: cases.filter((item) => item.status === "cancelled").length
        };
        const failedAttempts = attempts.filter((item) => ["failed", "rejected"].includes(item.status)).length;
        const metricItems = canReviewCases()
          ? [
              ["Open cases", caseCounts.open],
              ["In review", caseCounts.in_review],
              ["Resolved", caseCounts.resolved],
              ["Cancelled", caseCounts.cancelled],
              ["Failed uploads", failedAttempts]
            ]
          : [["Failed uploads", failedAttempts]];
        metrics.innerHTML = metricItems.map(([label, value]) =>
          `<div class="metric-card"><span class="metric-label">${escapeHtml(label)}</span><strong class="metric-value">${value}</strong></div>`
        ).join("");

        const filters = document.querySelector("#dashboard-filters");
        filters.hidden = !canReviewCases();
        const statusFilter = document.querySelector("#dashboard-status-filter").value;
        const priorityFilter = document.querySelector("#dashboard-priority-filter").value;
        const assignedFilter = document.querySelector("#dashboard-assigned-filter").checked;
        const visibleCases = cases.filter((item) =>
          (!statusFilter || item.status === statusFilter) &&
          (!priorityFilter || item.priority === priorityFilter) &&
          (!assignedFilter || item.assigned_reviewer_user_id === currentUser.id)
        );
        document.querySelector("#dashboard-cases").innerHTML = canReviewCases()
          ? (visibleCases.length
            ? `<ul class="dashboard-list">${visibleCases.slice(0, 5).map((item) =>
                `<li><strong>Review case</strong><small>${escapeHtml(formatStateLabel(item.priority))} priority · ${escapeHtml(formatDate(item.created_at))}</small><span class="status-badge">${escapeHtml(formatStateLabel(item.status))}</span></li>`
              ).join("")}</ul>`
            : dashboardEmpty("No review cases match the current filters."))
          : dashboardEmpty("Review queue is available to reviewers and administrators.");

        const documentsTitle = document.querySelector("#dashboard-documents-title");
        const documentList = document.querySelector("#dashboard-documents");
        if (canReviewCases()) {
          documentsTitle.textContent = "Latest documents";
          documentList.innerHTML = dashboardState.documents.length
            ? `<ul class="dashboard-list">${dashboardState.documents.slice(0, 5).map((item) =>
                `<li><strong>${escapeHtml(item.original_filename)}</strong><small>${escapeHtml(item.submitted_by_username || "Submitter unavailable")} · ${escapeHtml(formatDate(item.created_at))}</small>${item.latest_run ? `<span class="status-badge">${escapeHtml(formatStateLabel(item.latest_run.status))}</span>` : ""}</li>`
              ).join("")}</ul>`
            : dashboardEmpty("No processed documents yet.");
        } else {
          documentsTitle.textContent = "Recent upload attempts";
          documentList.innerHTML = dashboardState.attempts.length
            ? `<ul class="dashboard-list">${dashboardState.attempts.slice(0, 5).map((item) =>
                `<li><strong>${escapeHtml(item.original_filename || "Unnamed document")}</strong><small>${escapeHtml(formatDate(item.created_at))}</small><span class="status-badge">${escapeHtml(formatStateLabel(item.status))}</span></li>`
              ).join("")}</ul>`
            : dashboardEmpty("No upload attempts yet.");
        }
      };
      const loadDashboard = async () => {
        if (!currentUser) return;
        message("Loading dashboard…", "loading");
        try {
          const attemptsRequest = api("/intake-attempts?limit=50");
          if (canReviewCases()) {
            const [cases, documents, attempts] = await Promise.all([
              api("/review-cases?limit=100"),
              api("/documents?limit=5"),
              attemptsRequest
            ]);
            dashboardState.cases = cases;
            dashboardState.documents = documents;
            dashboardState.attempts = attempts;
          } else {
            dashboardState.cases = [];
            dashboardState.documents = [];
            dashboardState.attempts = await attemptsRequest;
          }
          if (canReviewCases()) await hydrateReviewCaseDetails();
          renderDashboard();
          if (canReviewCases()) renderReviewQueue();
          message("Dashboard updated.", "success");
        } catch (error) {
          message(error.message, "error");
        }
      };
      const renderUsers = (users) => {
        const list = document.querySelector("#users-list");
        list.innerHTML = users.length
          ? `<ul class="user-list">${users.map((user) => `
              <li class="user-row" data-user-id="${escapeHtml(user.id)}">
                <input class="user-name-input" name="username" value="${escapeHtml(user.username)}" maxlength="120" aria-label="Username">
                <select name="role" aria-label="Role">
                  ${["submitter", "reviewer", "admin"].map((role) => `<option value="${role}"${user.role === role ? " selected" : ""}>${escapeHtml(formatStateLabel(role))}</option>`).join("")}
                </select>
                <label class="user-state"><input name="is_active" type="checkbox"${user.is_active ? " checked" : ""}> Active</label>
                <button class="save-user-button" type="button">Save</button>
              </li>`).join("")}</ul>`
          : dashboardEmpty("No users have been created yet.");
      };
      const loadUsers = async () => {
        if (!currentUser || currentUser.role !== "admin") return;
        try {
          renderUsers(await api("/admin/users"));
        } catch (error) {
          message(error.message, "error");
        }
      };
      const updateUser = async (row, button) => {
        const username = row.querySelector('[name="username"]').value.trim();
        const role = row.querySelector('[name="role"]').value;
        const isActive = row.querySelector('[name="is_active"]').checked;
        if (!username) {
          message("Username is required.", "error");
          return;
        }
        if (!window.confirm("Apply this account change?")) return;
        setButtonBusy(button, true, "Saving…");
        message("Saving user changes…", "loading");
        try {
          await api(`/admin/users/${encodeURIComponent(row.dataset.userId)}`, {
            method: "PATCH",
            headers: {"Content-Type": "application/json", "X-CSRF-Token": csrfToken},
            body: JSON.stringify({username, role, is_active: isActive})
          });
          await loadUsers();
          message("User changes saved.", "success");
        } catch (error) {
          message(error.message, "error");
        } finally {
          setButtonBusy(button, false);
        }
      };
      const showAuthenticatedView = (user) => {
        currentUser = user;
        document.querySelector("#current-user-name").textContent = user.username;
        document.querySelector("#current-user-role").textContent = formatRoleLabel(user.role);
        applyRoleVisibility(user.role);
        document.body.classList.add("authenticated");
        document.body.classList.remove("session-loading");
        document.querySelector("#session-loading").hidden = true;
        document.querySelector("#login-form").hidden = true;
        document.querySelector("#workspace").hidden = false;
      };
      const showLoginView = (statusMessage = "", statusTone = "info") => {
        currentUser = null;
        csrfToken = null;
        currentCase = null;
        document.body.classList.remove("authenticated", "session-loading");
        document.querySelector("#session-loading").hidden = true;
        document.querySelector("#login-form").hidden = false;
        document.querySelector("#workspace").hidden = true;
        if (statusMessage) message(statusMessage, statusTone);
      };
      const loadSession = async () => {
        document.body.classList.add("session-loading");
        document.querySelector("#session-loading").hidden = false;
        try {
          const user = await api("/auth/me");
          await refreshCsrf();
          showAuthenticatedView(user);
          await loadDashboard();
          await loadUsers();
        } catch (error) {
          if (error.status === 401) showLoginView();
          else showLoginView("Unable to load your session. Please try again.", "error");
        }
      };
      let pendingCorrections = [];
      let currentRun = null;
      let currentCase = null;
      const verificationLabel = (value) => value === true ? "Verified" : value === false ? "Needs attention" : "Unavailable";
      const bindCaseActions = () => {
        const assignButton = document.querySelector("#assign-case");
        const cancelButton = document.querySelector("#cancel-case");
        const updateCase = async (button, endpoint, loadingText, successText) => {
          setButtonBusy(button, true, loadingText);
          message(loadingText, "loading");
          try {
            const updated = await api(endpoint, {
              method: "POST",
              headers: {"X-CSRF-Token": csrfToken}
            });
            currentCase = {...currentCase, ...updated};
            renderRun(currentRun);
            await loadDashboard();
            message(successText, "success");
          } catch (error) {
            message(error.message, "error");
          } finally {
            setButtonBusy(button, false);
          }
        };
        assignButton?.addEventListener("click", () =>
          updateCase(assignButton, `/review-cases/${encodeURIComponent(currentCase.id)}/assign`, "Assigning…", "Case assigned to you.")
        );
        cancelButton?.addEventListener("click", () =>
          updateCase(cancelButton, `/review-cases/${encodeURIComponent(currentCase.id)}/cancel`, "Cancelling…", "Case cancelled.")
        );
      };
      const renderRun = (run) => {
        currentRun = run;
        const fieldRows = (run.validation.fields || []).map((field) => `
          <article class="field-card ${escapeHtml(field.state)}">
            <div class="field-header">
              <h4>${escapeHtml(formatStateLabel(field.field))}</h4>
              <span class="status-badge">${escapeHtml(formatStateLabel(field.state))}</span>
            </div>
            <div class="field-values">
              <div><span class="field-value-label">Detected value</span><strong class="field-value-content">${escapeHtml(field.value || "Not available")}</strong></div>
              <div><span class="field-value-label">Confirmed value</span><strong class="field-value-content">${escapeHtml(field.validated_value || "Not confirmed")}</strong></div>
            </div>
            <p class="field-evidence">Evidence: ${escapeHtml((field.evidence_refs || []).join(", ") || "No evidence references")}</p>
            ${field.reason_code ? `<p class="field-reason">Review reason: ${escapeHtml(formatStateLabel(field.reason_code))}</p>` : ""}
            ${field.state === "accepted" ? "" : `<label class="field-correction">Correction<input data-field="${escapeHtml(field.field)}" value="${escapeHtml(field.value || "")}" maxlength="500"></label>`}
          </article>`).join("");
        const fieldsMarkup = fieldRows
          ? `<div class="field-list">${fieldRows}</div>
          <div class="action-row"><button id="save-correction" type="button">Save corrections</button></div>`
          : `<div class="empty-state"><strong>No extracted fields</strong><p>No fields are available for this processing run.</p></div>`;
        const caseContext = currentCase
          ? `<aside class="case-context" aria-labelledby="case-context-title">
              <h3 id="case-context-title">Case context</h3>
              <div class="case-context-item"><span class="case-context-label">Document</span><strong class="case-context-value">${escapeHtml(currentCase.document?.original_filename || "Document unavailable")}</strong></div>
              <div class="case-context-item"><span class="case-context-label">Submitted by</span><span class="case-context-value">${escapeHtml(currentCase.document?.submitted_by_username || "Submitter unavailable")}</span></div>
              <div class="case-context-item"><span class="case-context-label">Case status</span><span class="case-context-value">${escapeHtml(formatStateLabel(currentCase.status))}</span></div>
              <div class="case-context-item"><span class="case-context-label">Priority</span><span class="case-context-value">${escapeHtml(formatStateLabel(currentCase.priority))}</span></div>
              <div class="case-context-item"><span class="case-context-label">Created</span><span class="case-context-value">${escapeHtml(formatDate(currentCase.created_at))}</span></div>
              <div class="document-preview">
                <h4>Original document</h4>
                ${["image/jpeg", "image/png"].includes(currentCase.document?.mime_type)
                  ? `<img src="/documents/${encodeURIComponent(currentCase.document.document_id)}/content" alt="${escapeHtml(currentCase.document.original_filename || "Original document")}">`
                  : `<iframe src="/documents/${encodeURIComponent(currentCase.document?.document_id || "")}/content" title="Original document preview"></iframe>`}
              </div>
              ${["resolved", "cancelled"].includes(currentCase.status) ? "" : `<div class="case-actions"><button id="assign-case" type="button">Assign to me</button><button id="cancel-case" class="secondary" type="button">Cancel case</button></div>`}
            </aside>`
          : "";
        const layoutStart = currentCase ? `<div class="review-layout">${caseContext}<div class="run-review">` : `<div class="run-review">`;
        const layoutEnd = currentCase ? "</div></div>" : "</div>";
        const historyMarkup = currentCase
          ? `<section class="history-panel" aria-labelledby="history-title">
              <h3 id="history-title">Traceability</h3>
              <div class="verification-grid">
                <div class="verification-item"><span class="case-context-label">Extraction snapshot</span><strong>${escapeHtml(verificationLabel(currentCase.verification?.extraction_verified))}</strong></div>
                <div class="verification-item"><span class="case-context-label">Validation snapshot</span><strong>${escapeHtml(verificationLabel(currentCase.verification?.validation_verified))}</strong></div>
                <div class="verification-item"><span class="case-context-label">Manifest snapshot</span><strong>${escapeHtml(verificationLabel(currentCase.verification?.manifest_verified))}</strong></div>
              </div>
              <h4>Processing history</h4>
              ${(currentCase.run_history || []).length
                ? `<ul class="history-list">${currentCase.run_history.map((item) => `<li><strong>Run ${escapeHtml(String(item.run_number))} · ${escapeHtml(formatStateLabel(item.kind))}</strong><small>${escapeHtml(formatStateLabel(item.status))} · ${escapeHtml(formatDate(item.created_at))}</small></li>`).join("")}</ul>`
                : dashboardEmpty("No processing history available.")}
              <h4>Corrections</h4>
              ${(currentCase.corrections || []).length
                ? `<ul class="history-list">${currentCase.corrections.map((item) => `<li><strong>${escapeHtml(formatStateLabel(item.field))}</strong><small>${escapeHtml(item.detected_value || "Not available")} → ${escapeHtml(item.corrected_value || "Not available")} · ${escapeHtml(item.corrected_by_username || "Unknown reviewer")} · ${escapeHtml(formatDate(item.corrected_at))}</small></li>`).join("")}</ul>`
                : dashboardEmpty("No corrections recorded.")}
              ${(currentCase.issues || []).length
                ? `<h4>Issues</h4><ul class="history-list">${currentCase.issues.map((item) => `<li><strong>${escapeHtml(formatStateLabel(item.severity))} · ${escapeHtml(formatStateLabel(item.code))}</strong><small>${escapeHtml(item.message || "No additional details")}</small></li>`).join("")}</ul>`
                : ""}
            </section>`
          : "";
        document.querySelector("#result").hidden = false;
        document.querySelector("#result").innerHTML = `
          ${layoutStart}
          <div class="result-header">
            <div>
              <p class="result-eyebrow">Processing run</p>
              <h2>Run ${escapeHtml(run.processing_run_id)}</h2>
            </div>
            <span class="status-badge">${escapeHtml(formatStateLabel(run.status))}</span>
          </div>
          <div class="result-summary">
            <div class="summary-item"><span>Status</span><strong>${escapeHtml(formatStateLabel(run.status))}</strong></div>
            <div class="summary-item"><span>Validation outcome</span><strong>${escapeHtml(formatStateLabel(run.validation.outcome))}</strong></div>
          </div>
          <p class="review-note">${escapeHtml(run.validation.reason_code || "No review reason")}</p>
          ${fieldsMarkup}${historyMarkup}${layoutEnd}`;
        bindCaseActions();
        if (!fieldRows) return;
        document.querySelector("#save-correction").addEventListener("click", async () => {
          try {
            pendingCorrections = [...document.querySelectorAll("[data-field]")]
              .filter((input) => input.value.trim())
              .map((input) => ({field: input.dataset.field, value: input.value.trim()}));
            if (!pendingCorrections.length) throw new Error("Enter at least one correction.");
            showCorrectionPreview();
          } catch (error) { message(error.message, "error"); }
        });
      };
      const showCorrectionPreview = () => {
        const today = new Date();
        const warnings = pendingCorrections.map((correction) => {
          let warning = "";
          if (correction.field === "issue_date") {
            const parts = correction.value.split("/");
            if (parts.length === 3) {
              const candidate = new Date(Number(parts[2]), Number(parts[1]) - 1, Number(parts[0]));
              if (candidate > today) warning = "Future date";
            }
          }
          return `<tr><td>${escapeHtml(correction.field)}</td><td>${escapeHtml(correction.value)}</td><td class="${warning ? "needs_review" : "accepted"}">${escapeHtml(warning || "Ready to confirm")}</td></tr>`;
        }).join("");
        document.querySelector("#result").innerHTML += `
          <section id="correction-preview"><h3>Review corrections</h3>
          <p>These values have not been saved yet. Check them before confirming.</p>
          <div class="table-container"><table><thead><tr><th>Field</th><th>Entered value</th><th>Check</th></tr></thead><tbody>${warnings}</tbody></table></div>
          <div class="action-row"><button id="edit-corrections" type="button">Edit corrections</button>
          <button id="confirm-corrections" type="button">Confirm corrections</button></div></section>`;
        document.querySelector("#save-correction").disabled = true;
        document.querySelector("#edit-corrections").addEventListener("click", () => {
          document.querySelector("#correction-preview").remove();
          document.querySelector("#save-correction").disabled = false;
        });
        document.querySelector("#confirm-corrections").addEventListener("click", confirmCorrections);
      };
      const confirmCorrections = async () => {
        const confirmButton = document.querySelector("#confirm-corrections");
        setButtonBusy(confirmButton, true, "Saving corrections…");
        message("Saving corrections…", "loading");
        try {
          const result = await api(`/processing-runs/${encodeURIComponent(currentRun.processing_run_id)}/corrections/batch`, {
            method: "POST",
            headers: {"Content-Type": "application/json", "X-CSRF-Token": csrfToken},
            body: JSON.stringify({corrections: pendingCorrections, expected_run_id: currentRun.processing_run_id})
          });
          pendingCorrections = [];
          await refreshCsrf();
          renderRun(result);
          message("Corrections confirmed.", "success");
        } catch (error) { message(error.message, "error"); }
        finally { setButtonBusy(confirmButton, false); }
      };
      const escapeHtml = (value) => String(value).replace(/[&<>"']/g, (char) =>
        ({"&":"&amp;", "<":"&lt;", ">":"&gt;", '"':"&quot;", "'":"&#39;"}[char]));
      const loadRun = async (runId) => renderRun(await api(`/processing-runs/${encodeURIComponent(runId)}`));
      const uploadInput = document.querySelector("#invoice-file");
      const uploadDropzone = document.querySelector("#upload-dropzone");
      const uploadFileName = document.querySelector("#upload-file-name");
      const selectUploadFile = (file) => {
        if (!file) {
          uploadFileName.textContent = "No file selected";
          return false;
        }
        const extension = file.name.toLowerCase().split(".").pop();
        if (!["pdf", "jpg", "jpeg", "png"].includes(extension)) {
          uploadInput.value = "";
          uploadFileName.textContent = "No file selected";
          message("Select a PDF, JPEG, or PNG file.", "error");
          return false;
        }
        uploadFileName.textContent = `${file.name} · ${Math.ceil(file.size / 1024)} KB`;
        return true;
      };
      uploadInput.addEventListener("click", (event) => event.stopPropagation());
      uploadInput.addEventListener("change", (event) => selectUploadFile(event.target.files[0]));
      uploadDropzone.addEventListener("click", () => uploadInput.click());
      uploadDropzone.addEventListener("keydown", (event) => {
        if (event.key === "Enter" || event.key === " ") {
          event.preventDefault();
          uploadInput.click();
        }
      });
      uploadDropzone.addEventListener("dragover", (event) => {
        event.preventDefault();
        uploadDropzone.classList.add("is-dragging");
      });
      uploadDropzone.addEventListener("dragleave", () => uploadDropzone.classList.remove("is-dragging"));
      uploadDropzone.addEventListener("drop", (event) => {
        event.preventDefault();
        uploadDropzone.classList.remove("is-dragging");
        const file = event.dataTransfer.files[0];
        if (file) {
          uploadInput.files = event.dataTransfer.files;
          selectUploadFile(file);
        }
      });
      document.querySelector("#login-form").addEventListener("submit", async (event) => {
        event.preventDefault();
        const submitButton = event.target.querySelector('button[type="submit"]');
        setButtonBusy(submitButton, true, "Signing in…");
        message("Signing in…", "loading");
        try {
          const loginForm = new FormData(event.target);
          const loginCsrf = await api("/auth/login-csrf");
          await api("/auth/login", {
            method: "POST", headers: {"Content-Type": "application/json", "X-CSRF-Token": loginCsrf.csrf_token},
            body: JSON.stringify({username: loginForm.get("username"), password: loginForm.get("password")})
          });
          await refreshCsrf();
          showAuthenticatedView(await api("/auth/me"));
          await loadDashboard();
          await loadUsers();
          message("Signed in.", "success");
        } catch (error) { message(error.message, "error"); }
        finally { setButtonBusy(submitButton, false); }
      });
      document.querySelector("#logout-button").addEventListener("click", async (event) => {
        setButtonBusy(event.target, true, "Signing out…");
        message("Signing out…", "loading");
        try {
          await api("/auth/logout", {
            method: "POST",
            headers: {"X-CSRF-Token": csrfToken}
          });
          showLoginView("You have been signed out.", "success");
        } catch (error) { message(error.message, "error"); }
        finally { setButtonBusy(event.target, false); }
      });
      document.querySelector("#upload-form").addEventListener("submit", async (event) => {
        event.preventDefault();
        const submitButton = event.target.querySelector('button[type="submit"]');
        if (!selectUploadFile(uploadInput.files[0])) return;
        setButtonBusy(submitButton, true, "Processing document…");
        message("Processing document…", "loading");
        try {
          const result = await api("/documents", {
            method: "POST", headers: {"X-CSRF-Token": csrfToken}, body: new FormData(event.target)
          });
          currentCase = null;
          document.querySelector("#status-form input").value = result.processing_run_id;
          renderRun(await api(`/processing-runs/${encodeURIComponent(result.processing_run_id)}`));
          message("Invoice processed.", "success");
        } catch (error) { message(error.message, "error"); }
        finally { setButtonBusy(submitButton, false); }
      });
      document.querySelector("#status-form").addEventListener("submit", async (event) => {
        event.preventDefault();
        const submitButton = event.target.querySelector('button[type="submit"]');
        setButtonBusy(submitButton, true, "Loading run…");
        message("Loading processing run…", "loading");
        try { currentCase = null; await loadRun(event.target.run_id.value); message("Status loaded.", "success"); }
        catch (error) { message(error.message, "error"); }
        finally { setButtonBusy(submitButton, false); }
      });
      document.querySelector("#refresh-dashboard").addEventListener("click", async (event) => {
        setButtonBusy(event.target, true, "Refreshing…");
        await loadDashboard();
        setButtonBusy(event.target, false);
      });
      document.querySelector("#dashboard-status-filter").addEventListener("change", renderDashboard);
      document.querySelector("#dashboard-priority-filter").addEventListener("change", renderDashboard);
      document.querySelector("#dashboard-assigned-filter").addEventListener("change", renderDashboard);
      document.querySelector("#review-queue-list").addEventListener("click", (event) => {
        const button = event.target.closest(".open-case-button");
        if (button) loadReviewCase(button.dataset.caseId, button);
      });
      document.querySelector("#refresh-queue").addEventListener("click", async (event) => {
        setButtonBusy(event.target, true, "Refreshing…");
        await loadDashboard();
        setButtonBusy(event.target, false);
      });
      document.querySelector("#queue-status-filter").addEventListener("change", renderReviewQueue);
      document.querySelector("#queue-priority-filter").addEventListener("change", renderReviewQueue);
      document.querySelector("#queue-sort").addEventListener("change", renderReviewQueue);
      document.querySelector("#queue-assigned-filter").addEventListener("change", renderReviewQueue);
      document.querySelector("#users-list").addEventListener("click", (event) => {
        const button = event.target.closest(".save-user-button");
        if (button) updateUser(button.closest(".user-row"), button);
      });
      document.querySelector("#refresh-users").addEventListener("click", async (event) => {
        setButtonBusy(event.target, true, "Refreshing…");
        await loadUsers();
        setButtonBusy(event.target, false);
      });
      document.querySelector("#create-user-form").addEventListener("submit", async (event) => {
        event.preventDefault();
        const submitButton = event.target.querySelector('button[type="submit"]');
        setButtonBusy(submitButton, true, "Creating…");
        message("Creating user…", "loading");
        try {
          const form = new FormData(event.target);
          await api("/admin/users", {
            method: "POST",
            headers: {"Content-Type": "application/json", "X-CSRF-Token": csrfToken},
            body: JSON.stringify({
              username: form.get("username"),
              password: form.get("password"),
              role: form.get("role")
            })
          });
          event.target.reset();
          await loadUsers();
          message("User created.", "success");
        } catch (error) {
          message(error.message, "error");
        } finally {
          setButtonBusy(submitButton, false);
        }
      });
      loadSession();
    </script>
  </body>
</html>
"""
