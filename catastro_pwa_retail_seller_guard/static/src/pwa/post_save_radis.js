/* Additive visual enhancement. Uses existing PWA Radis button; no new API call
 * to Radis and no automatic sending. Safe to load with newer PWA releases.
 */
(() => {
  'use strict';
  let scheduled = false;
  let fetchedQuote = '';
  const sellerPath = '/catastro/app/quote/seller/';

  function enhanceQuoteDetail() {
    scheduled = false;
    const layout = document.querySelector('.quote-layout');
    if (!layout) { fetchedQuote = ''; return; }
    const card = layout.querySelector('.form-card');
    const header = card && card.querySelector('.row.space');
    const radis = card && card.querySelector('.quote-radis');
    if (!card || !header || !radis) return;
    // Put the existing send action immediately after the quotation header.
    if (header.nextElementSibling !== radis) header.insertAdjacentElement('afterend', radis);
    if (!radis.querySelector('.pwa-retail-radis-message')) {
      const send = radis.querySelector('button[data-action="quote-send-radis"]');
      const label = document.createElement('p');
      label.className = 'pwa-retail-radis-message';
      label.style.cssText = 'margin:.5rem 0;color:#51437b;font-size:.88rem;font-weight:600';
      label.textContent = send
        ? 'Proforma guardada. Puede enviarla a Radis desde aquí.'
        : 'Envío a Radis disponible cuando la proforma cumpla sus condiciones.';
      radis.insertBefore(label, send || null);
    }
    const pdfLink = card.querySelector('a[href*="/quote/pdf/"]');
    const id = pdfLink && pdfLink.getAttribute('href')?.match(/\/quote\/pdf\/(\d+)/)?.[1];
    if (!id || fetchedQuote === id) return;
    fetchedQuote = id;
    fetch(sellerPath + encodeURIComponent(id), {credentials:'same-origin',cache:'no-store'})
      .then(r => r.ok ? r.json() : Promise.reject(new Error('Sin información de vendedor')))
      .then(data => {
        if (!document.contains(radis) || fetchedQuote !== id) return;
        const node = document.createElement('div');
        node.className = 'pwa-seller-erp-info';
        node.style.cssText = 'font-size:.85rem;margin-top:.35rem';
        if (data.vendor_code) {
          node.textContent = 'Vendedor ERP: ' + data.vendor_code;
        } else {
          node.textContent = 'Código de vendedor no configurado. Solicite al administrador completarlo antes de enviar.';
          node.style.color = '#a43c2d';
        }
        const previous = radis.querySelector('.pwa-seller-erp-info');
        if (previous) previous.replaceWith(node); else radis.appendChild(node);
      }).catch(() => { /* The base app remains functional */ });
  }
  const observer = new MutationObserver(() => {
    if (scheduled) return;
    scheduled = true;
    queueMicrotask(enhanceQuoteDetail);
  });
  function init() {
    const app = document.querySelector('#app');
    if (!app) return;
    observer.observe(app,{childList:true,subtree:true});
    enhanceQuoteDetail();
  }
  if (document.readyState==='loading') document.addEventListener('DOMContentLoaded',init,{once:true});
  else init();
})();
