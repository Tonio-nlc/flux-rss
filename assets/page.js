(function(){
  if('scrollRestoration' in history)history.scrollRestoration='manual';
  var K='veille-lus',lus={},pos=0,titre=document.title,interne=false,B=document.body;
  try{lus=JSON.parse(localStorage.getItem(K))||{}}catch(e){}
  function marque(){document.querySelectorAll('.f').forEach(function(a){a.classList.toggle('lu',!!lus[a.hash.slice(1)])})}
  function vue(){
    var id=location.hash.slice(1),a=id&&document.getElementById('l-'+id),deja=document.querySelector('.lec.ouverte');
    if(deja)deja.classList.remove('ouverte');
    if(a){
      if(!deja)pos=window.scrollY;
      B.classList.add('lit');a.classList.add('ouverte');window.scrollTo(0,0);document.title=a.querySelector('h1').textContent;
      lus[id]=Date.now();
      var k=Object.keys(lus);if(k.length>600)k.sort(function(x,y){return lus[x]-lus[y]}).slice(0,200).forEach(function(x){delete lus[x]});
      try{localStorage.setItem(K,JSON.stringify(lus))}catch(e){}
    }else if(deja){B.classList.remove('lit');document.title=titre;marque();window.scrollTo(0,pos)}
  }
  document.addEventListener('click',function(e){
    if(e.target.closest('.ret,.gros')){
      e.preventDefault();B.classList.remove('lit');
      history.pushState(null,'',location.pathname);vue();return}
    var c=e.target.closest('.bar a');
    if(c){e.preventDefault();var d=document.getElementById(c.hash.slice(1));
      window.scrollTo({top:d.getBoundingClientRect().top+window.scrollY-52,behavior:matchMedia('(prefers-reduced-motion:reduce)').matches?'auto':'smooth'})}
  });
  window.addEventListener('hashchange',vue);window.addEventListener('popstate',vue);marque();vue();
  var liens=[].slice.call(document.querySelectorAll('.bar a')),bar=document.querySelector('.bar'),att=false;
  function suivre(){att=false;var on=null;
    liens.forEach(function(l){var d=document.getElementById(l.hash.slice(1));if(d&&d.getBoundingClientRect().top<150)on=l});
    liens.forEach(function(l){if(l.classList.contains('on')!==(l===on)){l.classList.toggle('on',l===on);if(l===on)bar.scrollTo({left:l.offsetLeft-20,behavior:'smooth'})}})}
  if(bar)window.addEventListener('scroll',function(){if(!att&&!B.classList.contains('lit')){att=true;requestAnimationFrame(suivre)}},{passive:true});
})();
