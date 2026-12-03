/* Información de producto para Catastro PWA.
 * Complemento aislado: NO modifica ni intercepta app.js, IndexedDB o SW.
 */
(() => {
  'use strict';
  const API = '/catastro/pwa-session/product-info';
  let current = 0;
  let inflight = null;

  function addEl(parent, tag, className, text) {
    const el = document.createElement(tag);
    if (className) el.className = className;
    if (text !== undefined && text !== null) el.textContent = String(text);
    parent.appendChild(el);
    return el;
  }

  function panelFor(dialog) {
    let panel = dialog.querySelector('[data-pwa-product-info]');
    if (!panel) {
      panel = addEl(dialog, 'section', 'pwa-product-info');
      panel.dataset.pwaProductInfo = '1';
      panel.setAttribute('aria-label', 'Información del producto');
    }
    return panel;
  }

  function section(panel, title, content) {
    const value = String(content || '').trim();
    if (!value) return;
    const box = addEl(panel, 'div', 'pwa-info-section');
    addEl(box, 'h4', '', title);
    addEl(box, 'p', '', value);
  }

  function draw(panel, info) {
    panel.replaceChildren();
    addEl(panel, 'h3', 'pwa-info-heading', 'Información del producto');
    if (info?.name) addEl(panel, 'h4', 'pwa-info-name', info.name);

    const facts = addEl(panel, 'dl', 'pwa-info-facts');
    const fact = (label, value) => {
      if (!value) return;
      addEl(facts, 'dt', '', label);
      addEl(facts, 'dd', '', value);
    };
    fact('Referencia interna', info?.sku);
    fact('Categoría', info?.category);
    fact('Marca', info?.brand);
    fact('Unidad', info?.uom);
    if (!facts.children.length) facts.remove();

    if (Array.isArray(info?.attributes) && info.attributes.length) {
      const box = addEl(panel, 'div', 'pwa-info-section');
      addEl(box, 'h4', '', 'Características');
      const list = addEl(box, 'dl', 'pwa-info-attributes');
      for (const item of info.attributes.slice(0, 35)) {
        if (!item?.name || !item?.value) continue;
        addEl(list, 'dt', '', item.name);
        addEl(list, 'dd', '', item.value);
      }
    }
    section(panel, 'Descripción del sitio web', info?.website_description);
    section(panel, 'Descripción comercial', info?.sales_description);
    section(panel, 'Información de la variante', info?.variant_description);
    if (Array.isArray(info?.website_categories) && info.website_categories.length) {
      section(panel, 'Categorías del sitio web', info.website_categories.join(' · '));
    }
    if (Array.isArray(info?.tags) && info.tags.length) {
      section(panel, 'Etiquetas', info.tags.join(' · '));
    }
    if (panel.children.length === 1 || (panel.children.length === 2 && info?.name)) {
      addEl(panel, 'p', 'pwa-info-empty', 'Este producto todavía no tiene descripción o características adicionales en Odoo.');
    }
  }

  function partnerFromButton(button) {
    // La foto ya contiene la URL autorizada, con el cliente del cotizador.
    const src = button.querySelector('img')?.getAttribute('src');
    if (!src) return null;
    try {
      const id = Number(new URL(src, location.href).searchParams.get('partner_id'));
      return Number.isSafeInteger(id) && id > 0 ? id : null;
    } catch (_) { return null; }
  }

  async function load(button, productId, partnerId) {
    // El JS base abre el modal durante el bubbling del mismo clic.
    // Un macrotask garantiza que el manejador original haya abierto el diálogo.
    await new Promise(resolve => setTimeout(resolve, 0));
    const dialog = document.getElementById('quote-image-dialog');
    if (!dialog || !dialog.open) return;
    const panel = panelFor(dialog);
    panel.replaceChildren();
    addEl(panel, 'p', 'pwa-info-loading', 'Consultando información del producto…');
    if (!partnerId) {
      panel.textContent = 'Seleccione un cliente para consultar la ficha del producto.';
      return;
    }
    if (inflight) inflight.abort();
    const abort = new AbortController();
    inflight = abort;
    const token = ++current;
    const timer = setTimeout(() => abort.abort(), 12000);
    try {
      const response = await fetch(API, {
        method: 'POST',
        credentials: 'same-origin',
        cache: 'no-store',
        headers: {'Content-Type': 'application/json'},
        body: JSON.stringify({jsonrpc: '2.0', method: 'call', params: {product_id: productId, partner_id: partnerId}, id: token}),
        signal: abort.signal,
      });
      if (!response.ok || !String(response.headers.get('content-type') || '').includes('json')) {
        throw new Error('El servidor no devolvió información válida.');
      }
      const result = await response.json();
      if (result.error) throw new Error(result.error.data?.message || result.error.message || 'Sin permiso para consultar el producto.');
      if (!result.result || Number(result.result.id) !== productId) throw new Error('El producto consultado no coincide.');
      if (token === current && dialog.open) draw(panel, result.result);
    } catch (error) {
      if (token === current && dialog.open) {
        panel.replaceChildren();
        addEl(panel, 'h3', 'pwa-info-heading', 'Información del producto');
        addEl(panel, 'p', 'pwa-info-error', error.name === 'AbortError'
          ? 'La consulta está tardando demasiado. La fotografía sigue disponible.'
          : 'No se pudieron consultar los detalles. Compruebe la conexión. La fotografía sigue disponible.');
      }
    } finally {clearTimeout(timer); if (inflight === abort) inflight = null;}
  }

  // Observación pasiva: no sustituir eventos de la PWA ni interceptar la ruta de imagen.
  document.addEventListener('click', (event) => {
    const button = event.target.closest('[data-action="quote-image"][data-id]');
    if (!button || button.disabled) return;
    const id = Number(button.dataset.id);
    if (!Number.isSafeInteger(id) || id < 1) return;
    const partnerId = partnerFromButton(button);
    void load(button, id, partnerId);
  }, true);
})();
