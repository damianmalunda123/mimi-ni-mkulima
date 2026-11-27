(function(){
  'use strict';
  const loaded=new Set();
  const modules=['home','account','chat','stream','about','settings','learn'];
  const loadCss=name=>{
    if(document.querySelector(`link[data-page-module="${name}"]`))return;
    const link=document.createElement('link');
    link.rel='stylesheet';
    link.href=`pages/${name}/${name}.css`;
    link.dataset.pageModule=name;
    document.head.appendChild(link);
  };
  const loadScript=name=>{
    if(loaded.has(name)||document.querySelector(`script[data-page-module="${name}"]`))return Promise.resolve();
    loaded.add(name);
    return new Promise(resolve=>{
      const script=document.createElement('script');
      script.src=`pages/${name}/${name}.js`;
      script.dataset.pageModule=name;
      script.onload=resolve;
      script.onerror=resolve;
      document.body.appendChild(script);
    });
  };
  const loadHtml=name=>{
    return fetch(`pages/${name}/${name}.html`).then(r=>r.ok?r.text(): '').then(html=>{
      const root=document.querySelector('#main');
      if(root&&html)root.dataset.pageTemplate=name;
    }).catch(()=>{});
  };
  window.MimiPageModules={
    activate(name){
      if(!modules.includes(name))return;
      loadCss(name);
      loadHtml(name);
      loadScript(name).then(()=>{
        const registry=window.MimiPageModuleRegistry||{};
        const module=registry[name];
        if(module&&typeof module.init==='function')module.init(document.querySelector('#main'));
      });
    }
  };
  window.MimiPageModules.activate('home');
})();
