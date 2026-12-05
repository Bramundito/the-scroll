'use strict';
const deck=document.getElementById('deck'),dots=document.getElementById('dots'),prev=document.getElementById('prev'),next=document.getElementById('next');
let stories=[],current=0,wheel=0;
const esc=v=>String(v??'').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
function url(v){try{const u=new URL(v);return u.protocol==='https:'?esc(u.href):''}catch{return ''}}
const num=n=>String(n).padStart(2,'0');
function card(c){const color=({coral:'peach',blue:'blue',yellow:'sand',lime:'sand'})[c.color]||'';return `<section class="card ${color}"><div class="label">${esc(c.type||'CONTEXT')}</div><h3>${esc(c.title)}</h3><p>${esc(c.body)}</p>${Array.isArray(c.bullets)&&c.bullets.length?`<ul>${c.bullets.map(x=>`<li>${esc(x)}</li>`).join('')}</ul>`:''}${(c.sources||[]).filter(x=>url(x.url)).map(x=>`<a href="${url(x.url)}" target="_blank" rel="noopener noreferrer">${esc(x.label||'Source')} ↗</a>`).join('')}</section>`}
function context(s,side){const cards=(s.cards||[]).filter(c=>(c.side==='right'?'right':'left')===side);return `<div class="intro"><h2>${side==='left'?'Understand<br>the bigger picture.':'Explore<br>additional context.'}</h2></div><p>${side==='left'?'Background, facts and details that help explain the story.':'Further reporting, perspectives and useful explanations.'}</p>${cards.map(card).join('')||'<p class="empty">No independently sourced additional context is attached yet.</p>'}`}
function render(s,i){const link=url(s.source_url);return `<section class="screen" id="story-${i}"><aside class="panel left"><div class="panel-head label">The details behind it <span>↗</span></div><div class="panel-body">${context(s,'left')}</div></aside><article class="panel center"><div class="panel-head"><strong>${num(i+1)} / ${num(stories.length)}</strong><span class="label pill">${esc(s.category)}</span></div><div class="panel-body" tabindex="0"><div class="hero" hidden data-index="${i}"><button class="back" aria-label="Previous image">←</button><button class="forward" aria-label="Next image">→</button><span class="media"></span></div><div class="caption" hidden></div><div class="meta"><span>${s.feed_preview?(s.verification?.status==='article_page_checked_preview'?'ORIGINAL PAGE CHECKED — SOURCE PREVIEW':'ORIGINAL REPORT — SOURCE PREVIEW'):'SOURCE-ATTRIBUTED REPORTING'}</span><span>${esc(s.published_at)}</span></div><h1>${esc(s.title)}</h1><p class="publisher">Reported by <strong>${esc(s.source_name)}</strong></p><p class="lead">${esc(s.lede)}</p>${link?`<a class="cta" href="${link}" target="_blank" rel="noopener noreferrer">↗ &nbsp; READ ORIGINAL REPORT <span>→</span></a>`:''}${s.feed_preview?'<p class="source-note">This preview links to the original report for the full article.</p>':''}${(s.sections||[]).length?`<div class="article">${s.sections.map(x=>`<h3>${esc(x.heading)}</h3><p>${esc(x.body)}</p>`).join('')}</div>`:''}<div class="mobile-context">${context(s,'left')}${context(s,'right')}</div></div></article><aside class="panel right"><div class="panel-head label">Another angle <span>↗</span></div><div class="panel-body">${context(s,'right')}</div></aside></section>`}
function gallery(el, story) {
  const images = (story.images || []).filter(image => image.display_allowed !== false && url(image.url));
  const caption = el.nextElementSibling;
  const media = el.querySelector('.media');
  const back = el.querySelector('.back');
  const forward = el.querySelector('.forward');
  let index = 0;

  function show() {
    el.querySelector('img')?.remove();
    el.hidden = caption.hidden = true;
    const image = images[index];
    back.hidden = forward.hidden = images.length < 2;
    if (!image) return;

    const label = image.caption || 'Publisher image';
    const source = url(image.source_page_url) || url(image.credit_url) || url(image.article_url) || url(story.source_url);
    const license = url(image.license_url);
    const attribution = source
      ? ` · <a href="${source}" target="_blank" rel="noopener noreferrer">${esc(image.creator || image.credit || 'Image source')} ↗</a>`
      : '';
    const licenseLink = license
      ? ` · <a href="${license}" target="_blank" rel="noopener noreferrer">License ↗</a>`
      : '';
    const img = document.createElement('img');
    img.alt = image.alt || label;
    img.onload = () => {
      if (!img.isConnected) return;
      el.hidden = caption.hidden = false;
    };
    img.referrerPolicy = 'no-referrer';
    img.onerror = () => {
      if (!img.isConnected) return;
      images.splice(index, 1);
      if (index >= images.length) index = 0;
      show();
    };
    img.src = new URL(image.url).href;
    el.prepend(img);
    const kind = {contextual: 'CONTEXT IMAGE', archival: 'ARCHIVAL IMAGE'}[image.image_context] || 'SOURCE IMAGE';
    media.textContent = `${kind} · ${index + 1} / ${images.length}`;
    caption.innerHTML = esc(label) + attribution + licenseLink;
  }
  function move(delta) {
    if (images.length < 2) return;
    index = (index + delta + images.length) % images.length;
    show();
  }
  back.onclick = () => move(-1);
  forward.onclick = () => move(1);
  let x, y;
  el.addEventListener('touchstart', event => {
    x = event.touches[0].clientX;
    y = event.touches[0].clientY;
  }, {passive: true});
  el.addEventListener('touchend', event => {
    const dx = event.changedTouches[0].clientX - x;
    const dy = event.changedTouches[0].clientY - y;
    if (Math.abs(dx) > 45 && Math.abs(dx) > Math.abs(dy)) move(dx < 0 ? 1 : -1);
  }, {passive: true});
  const observer = new IntersectionObserver(entries => {
    if (!entries.some(entry => entry.isIntersecting)) return;
    observer.disconnect();
    show();
  }, {root: deck});
  observer.observe(el.closest('.screen'));
}
function update(i){if(!stories.length)return;current=Math.max(0,Math.min(stories.length-1,i));document.getElementById('status').innerHTML=`${num(current+1)} / ${num(stories.length)} <span class="notice"> · ${esc(stories[current].category)}</span>`;[...dots.children].forEach((d,j)=>{d.classList.toggle('active',j===current);d.setAttribute('aria-current',j===current?'step':'false')});const active=dots.children[current];if(active)dots.scrollLeft=active.offsetLeft-dots.offsetLeft-dots.clientWidth/2;prev.disabled=current===0;next.disabled=current===stories.length-1;next.textContent=next.disabled?'CAUGHT UP ✓':'NEXT STORY →'}
function go(i){if(i<0||i>=stories.length)return;deck.scrollTo({top:i*deck.clientHeight,behavior:matchMedia('(prefers-reduced-motion: reduce)').matches?'instant':'smooth'});update(i)}
prev.onclick=()=>go(current-1);next.onclick=()=>go(current+1);deck.addEventListener('scroll',()=>update(Math.round(deck.scrollTop/Math.max(1,deck.clientHeight))),{passive:true});deck.addEventListener('wheel',e=>{if(Math.abs(e.deltaY)<Math.abs(e.deltaX))return;const inner=e.target.closest('.panel-body');if(inner&&(e.deltaY>0?inner.scrollTop+inner.clientHeight<inner.scrollHeight-2:inner.scrollTop>2))return;if(Math.abs(e.deltaY)<10)return;e.preventDefault();if(performance.now()-wheel>700){wheel=performance.now();go(current+Math.sign(e.deltaY))}},{passive:false});window.addEventListener('keydown',e=>{if(e.target.closest('a,button,input,textarea'))return;if(e.key==='ArrowRight'||e.key==='ArrowLeft'){e.preventDefault();go(current+(e.key==='ArrowRight'?1:-1))}});window.addEventListener('resize',()=>deck.scrollTo({top:current*deck.clientHeight,behavior:'instant'}));
(async()=>{try{const r=await fetch('./news.json',{cache:'no-store'});if(!r.ok)throw Error(`HTTP ${r.status}`);const edition=await r.json();if(edition.demo)throw Error('Demo edition is not verified reporting. Generate a current edition first.');stories=(edition.stories||[]).filter(s=>s.title);if(!stories.length)throw Error('No stories available');document.querySelector('.date').textContent=edition.date||'LATEST';deck.innerHTML=stories.map(render).join('');stories.forEach((s,i)=>{gallery(deck.querySelector(`[data-index="${i}"]`),s);const b=document.createElement('button');b.className='dot';b.setAttribute('aria-label',`Story ${i+1}: ${s.title}`);b.onclick=()=>go(i);dots.append(b)});update(0)}catch(e){deck.innerHTML=`<p class="loading">Unable to load the edition: ${esc(e.message)}. Check news.json and the publishing workflow.</p>`;prev.disabled=next.disabled=true}})();
