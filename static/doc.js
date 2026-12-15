(function(){
function init(root){
  (root||document).querySelectorAll('.code').forEach(function(w){
    if(w.dataset.ok)return;w.dataset.ok='1';
    var b=w.querySelector('.copy'),code=w.querySelector('pre');
    var c=w.querySelector('code[class*="language-"]');
    if(c&&window.hljs){try{hljs.highlightElement(c)}catch(e){}}
    if(!b)return;
    b.addEventListener('click',function(){
      var t=code.textContent;
      function ok(){if(window.xctToast)window.xctToast('Code copied!');b.textContent='Copied!';b.classList.add('ok');setTimeout(function(){b.textContent='Copy';b.classList.remove('ok')},1600)}
      function fb(){var a=document.createElement('textarea');a.value=t;a.style.cssText='position:fixed;opacity:0';
        document.body.appendChild(a);a.select();try{document.execCommand('copy');ok()}catch(e){}document.body.removeChild(a)}
      if(navigator.clipboard&&window.isSecureContext){navigator.clipboard.writeText(t).then(ok,fb)}else{fb()}
    });
  });
}
window.initDoc=init;
if(document.readyState==='loading'){document.addEventListener('DOMContentLoaded',function(){init()})}else{init()}
})();
