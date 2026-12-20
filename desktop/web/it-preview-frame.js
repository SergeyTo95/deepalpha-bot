(() => {
  'use strict';
  if (parent === window) return;
  const allowed = new Set(('div span header footer main nav section article aside h1 h2 h3 h4 h5 h6 p a ' +
    'ul ol li dl dt dd figure figcaption img table thead tbody tfoot tr th td caption pre code ' +
    'strong em small b i u s hr br blockquote details summary button label input select option textarea style').split(' '));
  const attrs = new Set('id class style alt title lang dir width height colspan rowspan aria-label'.split(' '));
  const safeImage = /^data:image\/(png|jpeg|gif|webp);base64,[a-zA-Z0-9+/=]+$/;
  const maxBytes = 256 * 1024;

  function preview(markup) {
    const template = document.createElement('template');
    // An inert template's children are never attached; only reconstructed tags are.
    template.innerHTML = markup;
    const result = document.createDocumentFragment();
    let nodes = 0;
    function copy(from, to, depth) {
      if (depth > 60) throw Error('depth');
      for (const child of from.childNodes) {
        if (++nodes > 6000) throw Error('nodes');
        if (child.nodeType === 3) { to.append(document.createTextNode(child.data)); continue; }
        if (child.nodeType !== 1 || child.namespaceURI !== 'http://www.w3.org/1999/xhtml' || !allowed.has(child.localName)) continue;
        const tag = child.localName;
        const el = document.createElement(tag);
        for (const attr of child.attributes) {
          if (attrs.has(attr.name) || (tag === 'img' && attr.name === 'src' && safeImage.test(attr.value))) {
            el.setAttribute(attr.name, attr.value);
          }
        }
        if (['button','input','select','textarea'].includes(tag)) {
          el.disabled = true;
          const value = child.getAttribute('value');
          if (tag === 'input' && value !== null) el.value = value;
          if (tag === 'input' && ['checkbox','radio','email','text','number','password'].includes(child.type)) el.type = child.type;
          if (tag === 'input') el.checked = child.checked;
          if (child.placeholder) el.placeholder = child.placeholder;
        }
        if (tag === 'option') el.selected = child.selected;
        if (tag === 'details') el.open = child.open;
        if (tag === 'style') el.textContent = child.textContent;
        else copy(child, el, depth + 1);
        to.append(el);
      }
    }
    copy(template.content,result,0);
    document.body.replaceChildren(result);
  }

  function receive(event) {
    if (event.source !== parent || event.data?.type !== 'velia-preview-content') return;
    const port = event.ports[0];
    if (!port) return;
    removeEventListener('message',receive);
    let ok = false;
    try {
      const markup = event.data.markup;
      if (typeof markup !== 'string' || new TextEncoder().encode(markup).length > maxBytes) throw Error('size');
      preview(markup); ok = true;
    } catch {
      document.body.replaceChildren();
    }
    port.postMessage({ok});
    port.close();
  }
  addEventListener('message',receive);
  parent.postMessage({type:'velia-preview-ready'},'*');
})();
