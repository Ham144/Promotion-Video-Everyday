/* Rachel credit packs widget (27 Nov 2026). Injected by app.page() into /mulai (EN) and /mulai/id (ID) via the CREDITS_JS marker.
   Renders the credit-pack pricing (#cr_packs), the buy box, and the "pay with credits" option in the order form (#cr_pay).
   Inert when /api/shop/config has no credits (config credits.enabled=false or Dodo off): the per-item card checkout stays as is. */
(function(){
const L='en';/* English-only shop (27 Nov 2026) */
const T={en:{credits:'credits',popular:'MOST POPULAR',buy:'Buy',per:'≈ {v} per video',eq:{starter:'2 videos + 1 image pack, or 6 image or copy packs',growth:'6 videos, or 15 image or copy packs',agency:'20 videos, or 50 image or copy packs'},
  email:'Email for your credits',go:'Continue to secure checkout',going:'Opening secure checkout…',err:'Checkout could not be created, please try again.',
  payCr:'Pay with credits',payCard:'Pay by card',costs:'This order costs <b>{c} credits</b>.',bal:'Your balance: <b>{b} credits</b> ({e}).',
  noWallet:'Have credits? Open the wallet link from your purchase, or <a href="/login?next=/mulai/credits">sign in with your email</a>.',
  low:'Not enough credits (need {c}, you have {b}). <a href="#pricing">Buy a pack</a> or pay by card.',useBtn:'Use {c} credits',
  wallet:'Wallet: {e} · {b} credits · <a href="/mulai/credits">history</a>',bought:'You chose {n}: {k} credits for {p}.'},
 id:{credits:'kredit',popular:'PALING LARIS',buy:'Beli',per:'≈ {v} per video',eq:{starter:'2 video + 1 carousel, atau 6 carousel',growth:'6 video, atau 15 carousel',agency:'20 video, atau 50 carousel'},
  email:'Email untuk kreditmu',go:'Lanjut ke checkout aman',going:'Membuka checkout aman…',err:'Checkout belum bisa dibuat, coba lagi.',
  payCr:'Bayar pakai kredit',payCard:'Bayar dengan kartu',costs:'Pesanan ini butuh <b>{c} kredit</b>.',bal:'Saldomu: <b>{b} kredit</b> ({e}).',
  noWallet:'Sudah punya kredit? Buka link dompet dari pembelianmu, atau <a href="/login?next=/mulai/id/kredit">masuk dengan email</a>.',
  low:'Kredit tidak cukup (butuh {c}, saldomu {b}). <a href="#pricing">Beli paket</a> atau bayar dengan kartu.',useBtn:'Pakai {c} kredit',
  wallet:'Dompet: {e} · {b} kredit · <a href="/mulai/id/kredit">riwayat</a>',bought:'Kamu memilih {n}: {k} kredit seharga {p}.'}}[L];
const q=s=>document.querySelector(s),esc=s=>String(s==null?'':s).replace(/[&<>"]/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;'}[c]));
const fm=(s,o)=>s.replace(/\{(\w+)\}/g,(_,k)=>o[k]);const $u=c=>'$'+(c/100).toFixed(2);
let C=null,ME=null,PACK=null;window.RACHEL_PAY=window.RACHEL_PAY||'card';
const idr=p=>L==='id'&&p.approx_idr?' <span class="crx">~Rp'+Math.round(p.approx_idr/1000)+'rb</span>':'';
function packs(){const box=q('#cr_packs');if(!box)return;if(!C){const s=q('#cr_section');if(s)s.hidden=true;const pi=q('#pi_section');if(pi)pi.classList.remove('secondary');return}
 box.innerHTML=C.packs.map(p=>'<div class="pcard crp'+(p.popular?' hot':'')+'">'+(p.popular?'<small>'+T.popular+'</small>':'<small>&nbsp;</small>')+'<b>'+esc(p.name)+'</b><div class="pp">'+$u(p.usd_cents)+idr(p)+'</div>'+
  '<div class="crn">'+p.credits+' '+T.credits+'</div><p>'+esc(T.eq[p.id]||'')+'<br><span class="crs">'+fm(T.per,{v:$u(Math.round(p.usd_cents*C.costs.short/p.credits))})+'</span></p>'+
  '<button type="button" class="btn '+(p.popular?'primary':'')+' crbuy" data-p="'+esc(p.id)+'">'+T.buy+' '+esc(p.name)+' · '+$u(p.usd_cents)+'</button></div>').join('');
 const cc=q('#cr_costs');if(cc)cc.textContent=fm(L==='id'?'Paket gambar atau copy {b} kredit · Video {c} kredit':'Image or copy pack {b} credits · Video {c} credits',{a:C.costs.poster,b:C.costs.carousel,c:C.costs.short});
 box.querySelectorAll('.crbuy').forEach(b=>b.onclick=()=>openBuy(b.dataset.p))}
function openBuy(id){PACK=C.packs.find(p=>p.id===id);const f=q('#cr_buy');if(!f||!PACK)return;f.hidden=false;
 q('#cr_pick').textContent=fm(T.bought,{n:PACK.name,k:PACK.credits,p:$u(PACK.usd_cents)});const e=q('#cr_email');if(e&&!e.value&&ME)e.value=ME.email;q('#cr_go').textContent=T.go+' · '+$u(PACK.usd_cents);f.scrollIntoView({behavior:'smooth',block:'center'})}
function ownerPw(){let el=q('#cr_owner_pw');if(el)return el;el=document.createElement('input');el.id='cr_owner_pw';el.type='password';el.maxLength=200;el.autocomplete='current-password';el.placeholder='Owner password';el.hidden=true;
 el.style.cssText='width:100%;min-height:46px;margin:8px 0;padding:10px 12px;border:1px solid #cbd5e1;border-radius:12px;font:inherit;box-sizing:border-box';
 const form=q('#cr_form'),btn=q('#cr_go');if(form&&btn)form.insertBefore(el,btn);return el}
async function buy(ev){ev.preventDefault();if(!PACK)return;const b=q('#cr_go'),m=q('#cr_err');m.textContent='';b.disabled=true;b.textContent=T.going;
 try{const r=await fetch('/api/shop/credits/checkout',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({pack_id:PACK.id,email:q('#cr_email').value,website:(q('#cr_hp')||{}).value||'',lang:L,owner_password:(ownerPw().value||''),utm:(window.rachelUtm?window.rachelUtm():{})})});
  const d=await r.json();if(d.owner_password_required){const pw=ownerPw();pw.hidden=false;pw.style.display='block';pw.focus();throw d.error||'Enter the owner password.'}
  if(!d.ok)throw d.error||T.err;if(d.granted){location.href=d.url||'/mulai/credits';return}
  try{window.fbq&&fbq('track','InitiateCheckout',{value:PACK.usd_cents/100,currency:'USD',content_name:'credits_'+PACK.id},{eventID:'icc-'+d.purchase_id})}catch(x){}
  setTimeout(()=>location.href=d.checkout_url,300)}catch(x){m.textContent=typeof x==='string'?x:T.err;b.disabled=false;b.textContent=T.go+' · '+$u(PACK.usd_cents)}}
function cost(){if(!C||typeof SEL==='undefined')return 0;return SEL.poster*C.costs.poster+SEL.carousel*C.costs.carousel+SEL.shorts.length*C.costs.short}
window.creditsRender=function(){const box=q('#cr_pay'),btn=q('#buy');if(!box||!btn)return;if(!C){box.hidden=true;window.RACHEL_PAY='card';return}box.hidden=false;
 const c=cost(),enough=ME&&ME.balance>=c&&c>0;if(window.RACHEL_PAY==='credits'&&!enough)window.RACHEL_PAY='card';
 let h='<label class="crr'+(window.RACHEL_PAY==='credits'?' on':'')+(enough?'':' off')+'"><input type="radio" name="crpay" value="credits" '+(window.RACHEL_PAY==='credits'?'checked':'')+(enough?'':' disabled')+'> <b>'+T.payCr+'</b><span>'+fm(T.costs,{c:c})+' '+
  (ME?(enough?fm(T.bal,{b:ME.balance,e:esc(ME.email)}):fm(T.low,{c:c,b:ME.balance})):T.noWallet)+'</span></label>'+
  '<label class="crr'+(window.RACHEL_PAY!=='credits'?' on':'')+'"><input type="radio" name="crpay" value="card" '+(window.RACHEL_PAY!=='credits'?'checked':'')+'> <b>'+T.payCard+'</b><span>'+esc(q('#total')?q('#total').textContent:'')+'</span></label>';
 box.innerHTML=h;box.querySelectorAll('input[name=crpay]').forEach(i=>i.onchange=()=>{window.RACHEL_PAY=i.value;if(typeof render==='function')render();else window.creditsRender()});
 const em=q('#email');if(window.RACHEL_PAY==='credits'){if(em&&ME){em.value=ME.email;em.readOnly=true}if(!btn.dataset.busy){btn.textContent=fm(T.useBtn,{c:c});btn.dataset.cr='1'}btn.disabled=!(c>0)}
 else{if(em&&em.readOnly)em.readOnly=false;if(btn.dataset.cr){delete btn.dataset.cr;btn.textContent=(L==='id'&&typeof IDBUY==='function')?IDBUY():'Pay with card'}}}
async function init(){try{const cf=await(await fetch('/api/shop/config')).json();C=cf.credits||null}catch(x){C=null}packs();
 if(!C){window.creditsRender();return}try{const r=await fetch('/api/shop/credits/me');if(r.ok){ME=await r.json()}}catch(x){}
 const w=q('#cr_wallet');if(w&&ME){w.innerHTML=fm(T.wallet,{e:esc(ME.email),b:ME.balance});w.hidden=false}
 if(ME&&ME.balance>0)window.RACHEL_PAY='credits';const f=q('#cr_form');if(f)f.onsubmit=buy;if(typeof render==='function'&&typeof CFG!=='undefined'&&CFG)render();else window.creditsRender()}
if(document.readyState==='loading')document.addEventListener('DOMContentLoaded',init);else init();
})();
