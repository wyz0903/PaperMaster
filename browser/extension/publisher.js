// Remember an institutional sign-in initiated by the reader in this tab.
document.addEventListener('click', event => {
  if (!event.isTrusted || event.button !== 0) return;
  const requested = event.composedPath().some(node => node instanceof Element &&
    /^(institutional sign in|zhejiang university of technology)$/i.test(node.textContent.trim().replace(/\s+/g, ' ')));
  if (requested) chrome.runtime.sendMessage({ type: 'sign-in' });
}, true);

// Only offer a full text already linked from this article or displayed in the viewer.
chrome.runtime.onMessage.addListener((request, sender, reply) => {
  if (request.type !== 'selected-paper') return;
  const article = location.pathname.match(/^\/document\/(\d+)/)?.[1] ||
    new URL(location.href).searchParams.get('arnumber');
  const links = new Set();
  for (const item of document.querySelectorAll('iframe[src], embed[src], object[data], a[href]')) {
    if (!item.getClientRects().length) continue;
    const link = new URL(item.src || item.href || item.data, location.href);
    if (link.origin !== location.origin) continue;
    const number = link.searchParams.get('arnumber');
    if (!article || (number ? article !== number : !link.pathname.endsWith('/' + article + '.pdf'))) continue;
    if (/supplement|supporting[- ]information|appendix/i.test(link.pathname + ' ' + item.textContent)) continue;
    if (link.pathname === '/stampPDF/getPDF.jsp' || /\.pdf$/i.test(link.pathname)) links.add(link.href);
  }
  reply(links.size === 1 ? [...links][0] : null);
});
