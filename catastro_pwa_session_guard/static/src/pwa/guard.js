/* Catastro PWA 18.0.1.0.2: additive session overlay.
 * Deliberately NEVER rewrites, imports or intercepts the original app.js.
 * No IndexedDB deletion, schema upgrade, service worker replacement or cache wipe.
 */
(() => {
  "use strict";
  const root = document.getElementById("app");
  const status = document.getElementById("pwa-session-check");
  if (!root || !status) return;
  const CURRENT = "/catastro/pwa-session/identity";
  let identity = null;
  let localRows = null;
  let localAccess = "pending";
  let checking = false;
  let timer = null;
  let closed = false;
  const text = value => String(value ?? "");
  const show = (title, detail) => {
    document.documentElement.classList.remove("pwa-session-verified");
    status.hidden = false;
    status.querySelector("strong").textContent = title;
    status.querySelector("p").textContent = detail;
  };
  const secured = () => Boolean(identity && identity.user_id && identity.company_id);
  const own = op => Boolean(secured() && op && Number(op.user_id) === identity.user_id &&
    Number(op.company_id) === identity.company_id && (!identity.retail || op.type === "quote"));
  const pendingRows = () => localRows || [];

  // Only read an already-opened database. Creating an empty IndexedDB database
  // here would prevent the original PWA from creating its object stores.
  async function readPending() {
    if (!secured() || !("indexedDB" in window)) return null;
    // Do not open IndexedDB before the original app creates its stores.
    if (!root.querySelector(".pending-item")) { localAccess = "not-rendered"; return null; }
    if (typeof indexedDB.databases === "function") {
      const dbs = await indexedDB.databases();
      if (!dbs.some(db => db.name === "conedera-field-app")) {
        localAccess = "empty";
        localRows = [];
        return [];
      }
    }
    return new Promise(resolve => {
      let done = false;
      const finish = value => {
        if (done) return;
        done = true;
        clearTimeout(timeout);
        resolve(value);
      };
      const timeout = setTimeout(() => finish(null), 3500);
      let request;
      try { request = indexedDB.open("conedera-field-app"); }
      catch (e) { localAccess = "denied"; finish(null); return; }
      request.onblocked = () => { localAccess = "blocked"; finish(null); };
      request.onerror = () => { localAccess = "denied"; finish(null); };
      request.onsuccess = () => {
        const db = request.result;
        if (!db.objectStoreNames.contains("pending")) {
          db.close(); localAccess = "missing"; finish(null); return;
        }
        try {
          const tx = db.transaction("pending", "readonly");
          const get = tx.objectStore("pending").getAll();
          get.onsuccess = () => {
            localAccess = "ok";
            localRows = (get.result || []).sort((a, b) => text(b.created_at).localeCompare(text(a.created_at)));
            finish(localRows);
          };
          get.onerror = () => { localAccess = "denied"; finish(null); };
          tx.oncomplete = () => db.close();
          tx.onabort = () => db.close();
        } catch (e) { db.close(); localAccess = "denied"; finish(null); }
      };
    });
  }
  function flagCards() {
    const cards = root.querySelectorAll(".pending-item");
    if (!cards.length) return;
    cards.forEach(card => { delete card.dataset.pwaOwn; });
    // Only unhide when every card can be tied to exactly one persisted row.
    if (!secured() || localAccess !== "ok" || !localRows || cards.length !== localRows.length) return;
    cards.forEach((card, i) => {
      if (own(localRows[i])) card.dataset.pwaOwn = "yes";
    });
  }
  const sanitizeLinks = () => {
    root.querySelectorAll('a[href^="/web"]').forEach(a => {
      const href = a.getAttribute("href") || "";
      if (!href.startsWith("/web/login") && !href.startsWith("/web/session/logout")) a.remove();
    });
  };
  function accountButtons() {
    const bar = root.querySelector("header.topbar .row");
    if (bar && !bar.querySelector('[data-pwa-signout="1"]')) {
      const b = document.createElement("button");
      b.type = "button";
      b.className = "btn btn-outline";
      b.dataset.pwaSignout = "1";
      b.style.cssText = "font-size:12px;padding:8px;min-height:38px";
      b.textContent = "Salir";
      bar.prepend(b);
    }
    const page = root.querySelector(".topbar h1")?.textContent?.trim().toLowerCase() || "";
    const content = root.querySelector("main.content");
    if (content && page === "más" && !content.querySelector("#pwa-session-account")) {
      const panel = document.createElement("section");
      panel.id = "pwa-session-account";
      panel.className = "card";
      panel.innerHTML = '<div class="card-title">Mi sesión</div><p class="card-sub"></p>';
      panel.querySelector("p").textContent = identity.user_name || "Usuario conectado";
      const button = document.createElement("button");
      button.type = "button";
      button.className = "btn btn-outline";
      button.dataset.pwaSignout = "1";
      button.textContent = "Cerrar sesión";
      panel.append(button);
      content.prepend(panel);
    }
  }
  function guardedDom() {
    if (!secured()) return;
    sanitizeLinks();
    accountButtons();
    flagCards();
    if (root.querySelector(".pending-item") && localAccess !== "ok" && !checking) {
      void refreshPending();
    }
  }
  let pendingRead = false;
  async function refreshPending() {
    if (pendingRead) return;
    pendingRead = true;
    try { await readPending(); flagCards(); }
    catch (e) { console.warn("Catastro: no se pudo comprobar Pendientes", e); }
    finally { pendingRead = false; }
  }
  async function verify() {
    if (checking || closed) return;
    checking = true;
    show("Verificando la sesión de Gestión Comercial…", "Conectando con Odoo. No elimine las cotizaciones pendientes.");
    try {
      const controller = new AbortController();
      timer = setTimeout(() => controller.abort(), 8000);
      const response = await fetch(CURRENT, {
        method: "POST", credentials: "same-origin", cache: "no-store",
        headers: {"content-type": "application/json"},
        body: JSON.stringify({jsonrpc:"2.0", method:"call", params:{}, id:1}),
        signal: controller.signal,
      });
      if (!response.ok || response.redirected || !(response.headers.get("content-type") || "").includes("json")) {
        throw new Error("No se pudo verificar una sesión de Odoo activa.");
      }
      const payload = await response.json();
      if (payload.error || !payload.result?.user_id || !payload.result?.company_id) {
        throw new Error(payload.error?.message || "No se pudo identificar el usuario y compañía activos.");
      }
      identity = {
        user_id: Number(payload.result.user_id),
        company_id: Number(payload.result.company_id),
        user_name: text(payload.result.user_name),
        retail: Boolean(payload.result.retail),
      };
      await readPending().catch(() => null);
      // A session check alone does not prove the PWA JavaScript has loaded.
      // Keep the actionable status visible until the original shell appears.
      const started = Date.now();
      const waitForApp = () => {
        if (!secured()) return;
        if (root.querySelector(".app-shell")) {
          status.hidden = true;
          document.documentElement.classList.add("pwa-session-verified");
          guardedDom();
        } else if (Date.now() - started < 12000) {
          setTimeout(waitForApp, 150);
        } else {
          show("La interfaz no terminó de cargar",
            "La sesión de Odoo está activa, pero el archivo original de la PWA no terminó de iniciar. " +
            "Verifique la actualización del módulo y vuelva a intentar. Sus operaciones locales no se han borrado.");
        }
      };
      waitForApp();
    } catch (e) {
      identity = null;
      show("No se pudo verificar la sesión", "Conéctese a Odoo y pulse Reintentar. " +
        text(e.message || e) + " Los datos locales siguen conservados.");
    } finally { clearTimeout(timer); checking = false; }
  }
  document.addEventListener("click", e => {
    const signout = e.target.closest('[data-pwa-signout="1"]');
    if (signout) {
      e.preventDefault(); e.stopImmediatePropagation();
      const n = pendingRows().filter(x => own(x) && !["synced", "warning", "conflict"].includes(x.state)).length;
      if (!confirm(n ? `Tiene ${n} operación(es) pendiente(s) guardadas en este dispositivo. No se borrarán. ¿Cerrar sesión?`
         : "¿Cerrar la sesión de Gestión Comercial? Los datos offline se conservarán.")) return;
      closed = true;
      identity = null;
      document.documentElement.classList.remove("pwa-session-verified");
      location.assign("/web/session/logout?redirect=%2Fcatastro%2Fapp");
      return;
    }
    if (e.target.closest('#pwa-session-check button')) {
      e.preventDefault(); e.stopImmediatePropagation();
      void verify();
      return;
    }
    if (!secured()) {
      const nav = e.target.closest('[data-nav], [data-action="sync"], [data-delete-pending]');
      if (nav) {e.preventDefault(); e.stopImmediatePropagation();}
    }
    if (e.target.closest('[data-action="sync"]') && localRows?.some(row => !own(row) && !["synced", "warning", "conflict"].includes(row.state))) {
      // Base sync is already server-protected but can abort all sends when a
      // shared browser contains other users' operations. Never expose/send them.
      e.preventDefault(); e.stopImmediatePropagation();
      alert("Hay operaciones de otra cuenta conservadas en este dispositivo. No se sincronizarán con esta sesión. Use una cuenta/dispositivo separado para sus pendientes.");
    }
  }, true);

  let mutationQueued = false;
  const observer = new MutationObserver(() => {
    if (mutationQueued || !secured()) return;
    mutationQueued = true;
    queueMicrotask(() => { mutationQueued = false; guardedDom(); });
  });
  observer.observe(root, {childList:true, subtree:true});
  window.addEventListener("focus", () => { if (secured()) void refreshPending(); });
  document.addEventListener("visibilitychange", () => {
    if (!document.hidden) void verify();
  });
  void verify();
})();
